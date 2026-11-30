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


def _write_skill(root: Path, dir_name: str, description: str = "测试 Skill") -> Path:
    path = root / dir_name / "SKILL.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"---\nname: {dir_name}\ndescription: {description}\n---\n\n# {dir_name}\n",
        encoding="utf-8",
    )
    return path


def test_agent_skill_options_respect_scope(tmp_path: Path):
    app, settings, opencode = _app(tmp_path)
    _write_skill(settings.home / "opencode" / "skills", "global-skill", "Global")
    _write_skill(opencode._store_skills(settings.active_project_id), "project-skill")
    client = TestClient(app, headers={"x-agentboard-token": settings.token})

    global_items = client.get("/api/agents/skills?scope=global").json()["skills"]
    assert [item["runtimeId"] for item in global_items] == ["global-skill"]
    assert global_items[0]["dir"] == "global-skill"

    project_items = client.get(
        "/api/agents/skills",
        params={"scope": "project", "projectId": settings.active_project_id},
    ).json()["skills"]
    assert {item["runtimeId"] for item in project_items} == {
        "global-skill",
        "project-skill",
    }


def test_save_agent_links_and_unlinks_skills(tmp_path: Path, monkeypatch):
    app, settings, opencode = _app(tmp_path)
    monkeypatch.setattr(opencode, "reload", lambda *args, **kwargs: {"ok": True, "output": "stub"})
    monkeypatch.setattr(opencode, "_agent_visible", lambda *args: True)
    _write_skill(settings.home / "opencode" / "skills", "bw-i18n", "i18n helper")
    client = TestClient(app, headers={"x-agentboard-token": settings.token})

    payload = {
        "id": "bw-fe",
        "scope": "global",
        "description": "bw-web 前端开发",
        "mode": "primary",
        "permissions": [{"action": "edit", "resource": "*", "effect": "allow"}],
        "skills": [{"scope": "global", "projectId": None, "dir": "bw-i18n"}],
        "body": "你是 bw-web 前端开发 Agent。",
    }
    response = client.post("/api/agents", json=payload)

    assert response.status_code == 200, response.text
    target = settings.home / "opencode" / "agents" / "bw-fe.md"
    text = target.read_text(encoding="utf-8")
    assert "agentboard:skills:start" in text
    assert 'resource: "bw-i18n"' in text
    assert "## 可用 Skills" in text

    detail = client.get("/api/agents/bw-fe", params={"scope": "global"}).json()
    assert detail["body"] == "你是 bw-web 前端开发 Agent。"
    assert [item["runtimeId"] for item in detail["skills"]] == ["bw-i18n"]
    assert detail["missingSkills"] == []

    listed = client.get("/api/agents?scope=global").json()["agents"]
    assert listed[0]["skillCount"] == 1

    payload["skills"] = []
    response = client.post("/api/agents", json=payload)
    assert response.status_code == 200, response.text
    text = target.read_text(encoding="utf-8")
    assert "agentboard:skills" not in text
    assert 'resource: "bw-i18n"' not in text


def test_project_agent_can_link_nested_project_skill(tmp_path: Path, monkeypatch):
    app, settings, opencode = _app(tmp_path)
    monkeypatch.setattr(opencode, "reload", lambda *args, **kwargs: {"ok": True, "output": "stub"})
    monkeypatch.setattr(opencode, "_agent_visible", lambda *args: True)
    _write_skill(opencode._store_skills(settings.active_project_id), "teams/release")
    client = TestClient(app, headers={"x-agentboard-token": settings.token})

    payload = {
        "id": "release-helper",
        "scope": "project",
        "projectId": settings.active_project_id,
        "description": "release helper",
        "mode": "subagent",
        "permissions": [],
        "skills": [
            {
                "scope": "project",
                "projectId": settings.active_project_id,
                "dir": "teams/release",
            }
        ],
        "body": "你是发布助手。",
    }
    response = client.post("/api/agents", json=payload)
    assert response.status_code == 200, response.text

    detail = client.get(
        "/api/agents/release-helper",
        params={"scope": "project", "projectId": settings.active_project_id},
    ).json()
    assert [item["runtimeId"] for item in detail["skills"]] == ["release"]
    assert 'resource: "release"' in (
        settings.home
        / "projects"
        / settings.active_project_id
        / "agents"
        / "release-helper.md"
    ).read_text(encoding="utf-8")


def test_global_agent_cannot_link_project_skill(tmp_path: Path):
    app, settings, opencode = _app(tmp_path)
    _write_skill(opencode._store_skills(settings.active_project_id), "project-skill")
    client = TestClient(app, headers={"x-agentboard-token": settings.token})

    response = client.post(
        "/api/agents/preview",
        json={
            "id": "demo",
            "scope": "global",
            "description": "x",
            "skills": [
                {
                    "scope": "project",
                    "projectId": settings.active_project_id,
                    "dir": "project-skill",
                }
            ],
            "body": "demo",
        },
    )

    assert response.status_code == 400
    assert "不在当前作用域" in response.json()["detail"]

    assert not (settings.home / "opencode" / "agents" / "demo.md").exists()