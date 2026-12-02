import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agentboard.app import create_app
from agentboard.config import Settings
from agentboard.services.api_index import ApiIndexStore
from agentboard.services.checks import CheckService
from agentboard.services.impact import ImpactService, _unique_paths


def test_unique_paths_ignores_assets_and_trims_noise():
    text = """
    goto /apps
    http://localhost:3010/apps
    http://localhost:3010/assets/app.js
    /baseUser/current{}b18140b6-token
    /agingFault/createAgingFault?x=1
    """
    paths = _unique_paths(text)
    assert "/apps" in paths
    assert "/agingFault/createAgingFault" in paths
    assert "/baseUser/current" in paths
    assert not any(item.startswith("/assets") for item in paths)
    assert "/localhost" not in paths


def test_check_service_inspects_package_scripts(tmp_path: Path):
    project = tmp_path / "demo"
    project.mkdir()
    (project / "package.json").write_text(
        json.dumps({"scripts": {"lint": "eslint .", "build": "vite build"}}),
        encoding="utf-8",
    )
    (project / "pnpm-lock.yaml").write_text("", encoding="utf-8")
    settings = Settings(home=tmp_path / "home")
    settings.add_project(str(project), "demo")
    info = CheckService(settings).inspect()
    assert info["manager"] == "pnpm"
    assert info["presets"] == ["lint", "build"]
    assert info["scripts"]["lint"] == "eslint ."


def test_impact_test_uses_recent_run_events(tmp_path: Path):
    project = tmp_path / "demo"
    project.mkdir()
    settings = Settings(home=tmp_path / "home")
    settings.add_project(str(project), "demo")
    app = create_app(settings)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})

    created = client.post(
        "/api/test-cases",
        json={
            "projectId": settings.active_project_id,
            "name": "创建应用",
            "url": "http://127.0.0.1:3010/apps",
            "steps": "goto /apps\nclick text=添加",
        },
    )
    case_id = created.json()["case"]["id"]
    store = app.state.test_cases
    run = store.create_run(case_id, settings.active_project_id)
    run_id = run["id"]
    store.add_run_event(
        run_id,
        {
            "kind": "http",
            "level": "error",
            "text": "500 POST /demo/create",
            "status": 500,
            "url": "http://127.0.0.1:3010/demo/create",
            "at": "2026-12-01T09:31:44.000",
        },
    )
    store.finish_run(
        run_id,
        status="failed",
        duration_ms=1000,
        error="500 POST /demo/create",
        page_url="http://127.0.0.1:3010/apps",
    )

    connection = sqlite3.connect(settings.db_path)
    connection.execute(
        """
        INSERT INTO kb_api_endpoints
            (id, project_id, domain, method, path, operation_id, summary, tags,
             service_file, service_name, updated_at)
        VALUES ('api-create', ?, 'demo', 'POST', '/demo/create', 'createDemo',
                '创建', '', 'src/services/demo.ts', 'DemoApi',
                '2026-01-01T00:00:00')
        """,
        (settings.active_project_id,),
    )
    connection.commit()
    connection.close()

    result = ImpactService(settings).test(case_id)

    assert result["runs"][0]["id"] == run_id
    assert any(item["path"] == "/demo/create" for item in result["endpoints"])
    assert any(item["name"] == "DemoApi" for item in result["services"])


def test_check_service_rejects_missing_manager(tmp_path: Path, monkeypatch):
    project = tmp_path / "demo"
    project.mkdir()
    (project / "package.json").write_text(
        json.dumps({"scripts": {"lint": "eslint ."}}), encoding="utf-8"
    )
    settings = Settings(home=tmp_path / "home")
    settings.add_project(str(project), "demo")
    monkeypatch.setattr("agentboard.services.checks.shutil.which", lambda _name: None)

    with pytest.raises(ValueError, match="找不到包管理器"):
        CheckService(settings).run("lint")


def test_api_index_reverse_page_lookup(tmp_path: Path):
    project = tmp_path / "demo"
    project.mkdir()
    settings = Settings(home=tmp_path / "home")
    settings.add_project(str(project), "demo")
    store = ApiIndexStore(settings)
    pid = settings.active_project_id
    connection = sqlite3.connect(settings.db_path)
    connection.execute(
        """
        INSERT INTO kb_api_endpoints
            (id, project_id, domain, method, path, operation_id, summary, tags,
             service_file, service_name, updated_at)
        VALUES ('api-1', ?, 'demo', 'GET', '/demo/list', 'listDemo', '列表', '',
                'src/services/demo.ts', 'DemoApi', '2026-01-01T00:00:00')
        """,
        (pid,),
    )
    connection.execute(
        """
        INSERT INTO kb_api_pages
            (project_id, endpoint_id, app, page_file, route_path, confidence,
             evidence, updated_at)
        VALUES (?, 'api-1', 'demo-app', 'src/pages/demo/index.tsx', '/demo',
                'high', 'import demoApi from @/api', '2026-01-01T00:00:00')
        """,
        (pid,),
    )
    connection.commit()
    connection.close()
    result = store.endpoints_for_page(pid, "src/pages/demo/index.tsx")
    assert result["count"] == 1
    assert result["endpoints"][0]["path"] == "/demo/list"
    assert result["endpoints"][0]["pages"][0]["routePath"] == "/demo"