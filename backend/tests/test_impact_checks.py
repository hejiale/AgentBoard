import json
import sqlite3
from pathlib import Path

from agentboard.config import Settings
from agentboard.services.api_index import ApiIndexStore
from agentboard.services.checks import CheckService
from agentboard.services.impact import _unique_paths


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