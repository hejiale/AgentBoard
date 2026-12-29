import time
import tomllib
from pathlib import Path

from fastapi.testclient import TestClient

from agentboard.app import create_app
from agentboard.config import Settings
from agentboard.services.opencode import OpenCodeService


def _app(tmp_path: Path):
    home = tmp_path / "home"
    settings = Settings(home=home)
    project = tmp_path / "bw-web"
    project.mkdir()
    settings.update({"projectRoot": str(project)})
    app = create_app(settings)
    opencode: OpenCodeService = app.state.opencode
    opencode._models = []
    opencode._paths = {"config": str(home / "opencode")}
    opencode._paths_at = time.time()
    opencode.reload = lambda *args, **kwargs: {"ok": True, "output": "stub"}  # type: ignore[method-assign]
    opencode._agent_visible = lambda *args: True  # type: ignore[method-assign]
    return app, settings, opencode


def test_export_skill_and_agent_to_codex_global(tmp_path: Path, monkeypatch):
    app, settings, _ = _app(tmp_path)
    codex_agents = tmp_path / "codex" / "agents"
    codex_skills = tmp_path / "user-home" / ".agents" / "skills"
    monkeypatch.setattr(
        "agentboard.services.opencode.codex_agents_dir", lambda: codex_agents
    )
    monkeypatch.setattr(
        "agentboard.services.opencode.codex_skills_dir", lambda: codex_skills
    )
    client = TestClient(app, headers={"x-agentboard-token": settings.token})

    created_skill = client.post(
        "/api/skills",
        json={
            "dir": "demo-skill",
            "name": "Demo Skill",
            "description": "Use this demo skill.",
            "body": "Follow the demo steps.",
            "scope": "global",
        },
    )
    assert created_skill.status_code == 200, created_skill.text
    source_skill = settings.home / "opencode" / "skills" / "demo-skill"
    (source_skill / "references").mkdir()
    (source_skill / "references" / "notes.md").write_text("notes\n", encoding="utf-8")

    exported_skill = client.post(
        "/api/skills/global-export",
        json={
            "scope": "global",
            "dir": "demo-skill",
            "targets": ["codex"],
        },
    )
    assert exported_skill.status_code == 200, exported_skill.text
    skill_result = exported_skill.json()["results"][0]
    assert skill_result["target"] == "codex"
    assert skill_result["status"] == "written"
    assert (codex_skills / "demo-skill" / "SKILL.md").is_file()
    assert (codex_skills / "demo-skill" / "references" / "notes.md").read_text(
        encoding="utf-8"
    ) == "notes\n"

    created_agent = client.post(
        "/api/agents",
        json={
            "id": "bw-fe",
            "scope": "project",
            "description": "Frontend development agent",
            "mode": "primary",
            "model": "alibaba/qwen3.8-max",
            "permissions": [
                {"action": "edit", "resource": "apps/*/src/**", "effect": "allow"}
            ],
            "skills": [
                {"scope": "global", "projectId": None, "dir": "demo-skill"}
            ],
            "body": "You are the bw-web frontend agent.",
        },
    )
    assert created_agent.status_code == 200, created_agent.text

    exported_agent = client.post(
        "/api/agents/global-export",
        json={
            "id": "bw-fe",
            "scope": "project",
            "targets": ["opencode", "codex"],
        },
    )
    assert exported_agent.status_code == 200, exported_agent.text
    payload = exported_agent.json()
    statuses = {item["target"]: item["status"] for item in payload["results"]}
    assert statuses == {"opencode": "already-synced", "codex": "written"}

    target = codex_agents / "bw-fe.toml"
    data = tomllib.loads(target.read_text(encoding="utf-8"))
    assert data["name"] == "bw-fe"
    assert data["description"] == "Frontend development agent"
    assert data["developer_instructions"] == "You are the bw-web frontend agent."
    assert "可用 Skills" not in data["developer_instructions"]
    assert data["skills"]["config"] == [{"name": "demo-skill", "enabled": True}]
    assert any("模型" in item for item in payload["warnings"])
    assert any("权限规则" in item for item in payload["warnings"])
    assert all("缺少关联 Skill" not in item for item in payload["warnings"])

    target.write_text("# hand-written\n", encoding="utf-8")
    conflict = client.post(
        "/api/agents/global-export",
        json={
            "id": "bw-fe",
            "scope": "project",
            "targets": ["codex"],
        },
    )
    assert conflict.status_code == 400
    assert "已存在同名文件" in conflict.json()["detail"]
    assert target.read_text(encoding="utf-8") == "# hand-written\n"

    overwritten = client.post(
        "/api/agents/global-export",
        json={
            "id": "bw-fe",
            "scope": "project",
            "targets": ["codex"],
            "overwrite": True,
        },
    )
    assert overwritten.status_code == 200, overwritten.text
    assert "developer_instructions" in target.read_text(encoding="utf-8")
    backup_id = overwritten.json()["results"][0]["backupId"]
    backup = app.state.backups.get(backup_id)
    assert backup is not None
    backup_file = next(item["snapshot"] for item in backup["files"] if item["snapshot"])
    assert Path(backup_file).read_text(encoding="utf-8") == "# hand-written\n"


def test_export_project_skill_to_opencode_global_and_conflict(tmp_path: Path):
    app, settings, opencode = _app(tmp_path)
    other = tmp_path / "other-project"
    other.mkdir()
    other_project = settings.add_project(str(other))
    client = TestClient(app, headers={"x-agentboard-token": settings.token})
    reload_calls: list[tuple] = []
    opencode.reload = lambda *args, **kwargs: (  # type: ignore[method-assign]
        reload_calls.append(args) or {"ok": True, "output": "stub"}
    )

    created = client.post(
        "/api/skills",
        json={
            "dir": "shared-skill",
            "description": "Project skill",
            "body": "Project skill body.",
            "scope": "project",
            "projectId": other_project["id"],
        },
    )
    assert created.status_code == 200, created.text
    global_target = settings.home / "opencode" / "skills" / "shared-skill"
    assert not global_target.exists()

    exported = client.post(
        "/api/skills/global-export",
        json={
            "scope": "project",
            "projectId": other_project["id"],
            "dir": "shared-skill",
            "targets": ["opencode"],
        },
    )
    assert exported.status_code == 200, exported.text
    result = exported.json()["results"][0]
    assert result["status"] == "written"
    assert (global_target / "SKILL.md").is_file()
    assert reload_calls

    (global_target / "handwritten.txt").write_text("keep\n", encoding="utf-8")
    conflict = client.post(
        "/api/skills/global-export",
        json={
            "scope": "project",
            "projectId": other_project["id"],
            "dir": "shared-skill",
            "targets": ["opencode"],
        },
    )
    assert conflict.status_code == 400
    assert "已存在同名文件" in conflict.json()["detail"]
    assert (global_target / "handwritten.txt").is_file()

    overwritten = client.post(
        "/api/skills/global-export",
        json={
            "scope": "project",
            "projectId": other_project["id"],
            "dir": "shared-skill",
            "targets": ["opencode"],
            "overwrite": True,
        },
    )
    assert overwritten.status_code == 200, overwritten.text
    assert not (global_target / "handwritten.txt").exists()
    assert (global_target / "SKILL.md").is_file()
