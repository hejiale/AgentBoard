from pathlib import Path
import time

from fastapi.testclient import TestClient

from agentboard.app import create_app
from agentboard.config import Settings
from agentboard.services.opencode import OpenCodeService


def _app(tmp_path: Path):
    project = tmp_path / "bw-web"
    project.mkdir()
    (project / "pnpm-workspace.yaml").write_text("packages: []\n", encoding="utf-8")
    home = tmp_path / "home"
    settings = Settings(home=home)
    settings.update({"projectRoot": str(project)})
    app = create_app(settings)
    opencode: OpenCodeService = app.state.opencode
    opencode._models = []
    opencode._paths = {"config": str(home / "opencode")}
    opencode._paths_at = time.time()
    return app, settings, opencode


def test_session_is_public_and_mutations_require_token(tmp_path: Path):
    app, settings, _ = _app(tmp_path)
    client = TestClient(app)

    session = client.get("/api/session")
    assert session.status_code == 200
    assert session.json()["token"] == settings.token

    assert client.get("/api/agents").status_code == 401
    ok = client.get("/api/agents", headers={"x-agentboard-token": settings.token})
    assert ok.status_code == 200
    assert ok.json()["agents"] == []


def test_save_agent_writes_markdown_and_marks_owned(tmp_path: Path, monkeypatch):
    app, settings, opencode = _app(tmp_path)
    monkeypatch.setattr(opencode, "reload", lambda *args, **kwargs: {"ok": True, "output": "stub"})
    monkeypatch.setattr(opencode, "_agent_visible", lambda *args: True)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})

    response = client.post(
        "/api/agents",
        json={
            "id": "bw-fe",
            "scope": "project",
            "description": "bw-web 前端开发",
            "mode": "primary",
            "model": None,
            "permissions": [
                {"action": "edit", "resource": "*", "effect": "allow"},
            ],
            "body": "你是 bw-web 前端开发 Agent。",
        },
    )

    assert response.status_code == 200, response.text
    target = (
        settings.home
        / "projects"
        / settings.active_project_id
        / "agents"
        / "bw-fe.md"
    )
    assert target.exists()
    text = target.read_text(encoding="utf-8")
    assert "description:" in text
    assert "你是 bw-web 前端开发 Agent。" in text
    assert f"project:{settings.active_project_id}:bw-fe" in app.state.backups.owned()["project"]

    listed = client.get("/api/agents").json()["agents"]
    assert [item["id"] for item in listed] == ["bw-fe"]
    assert listed[0]["owned"] is True


def test_preview_does_not_write(tmp_path: Path):
    app, settings, _ = _app(tmp_path)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})

    response = client.post(
        "/api/agents/preview",
        json={"id": "demo", "scope": "global", "description": "x", "body": ""},
    )

    assert response.status_code == 200
    assert response.json()["markdown"].startswith("---")
    assert not (settings.home / "opencode" / "agents" / "demo.md").exists()