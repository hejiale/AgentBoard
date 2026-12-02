from pathlib import Path
import time

from fastapi.testclient import TestClient

from agentboard.app import create_app
from agentboard.config import Settings


def _setup(tmp_path: Path, project_count: int = 1):
    home = tmp_path / "home"
    (home / "opencode" / "agents").mkdir(parents=True)
    (home / "opencode" / "skills").mkdir(parents=True)
    settings = Settings(home=home)
    projects = []
    for index in range(project_count):
        path = tmp_path / f"project-{index + 1}"
        (path / ".opencode" / "agents").mkdir(parents=True, exist_ok=True)
        (path / "skills").mkdir(parents=True, exist_ok=True)
        projects.append(settings.add_project(str(path), f"项目 {index + 1}"))
    app = create_app(settings)
    opencode = app.state.opencode
    opencode._paths = {"config": str(home / "opencode")}
    opencode._paths_at = time.time()
    opencode.reload = lambda *args, **kwargs: {"ok": True, "output": "stub"}  # type: ignore
    opencode._agent_visible = lambda *args: True  # type: ignore
    return (
        TestClient(app, headers={"x-agentboard-token": settings.token}),
        settings,
        opencode,
        projects,
    )


def _write_agent(root: Path, agent_id: str, body: str) -> Path:
    path = root / ".opencode" / "agents" / f"{agent_id}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"---\ndescription: {agent_id}\nmode: primary\n---\n\n{body}\n", encoding="utf-8"
    )
    return path


def _write_skill(root: Path, name: str, description: str) -> Path:
    path = root / "skills" / name / "SKILL.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n\n{description}\n",
        encoding="utf-8",
    )
    return path


def test_legacy_project_files_are_migrated_into_store(tmp_path: Path):
    project = tmp_path / "project-1"
    (project / ".opencode" / "agents").mkdir(parents=True)
    (project / "skills").mkdir(parents=True)
    legacy_agent = _write_agent(project, "legacy-agent", "legacy body")
    legacy_skill = _write_skill(project, "legacy-skill", "legacy skill")

    client, settings, _, projects = _setup(tmp_path)
    state = client.get("/api/projects").json()
    project_id = state["activeProjectId"]

    store_agent = settings.home / "projects" / project_id / "agents" / "legacy-agent.md"
    store_skill = (
        settings.home / "projects" / project_id / "skills" / "legacy-skill" / "SKILL.md"
    )
    assert store_agent.exists()
    assert store_skill.exists()
    assert legacy_agent.exists()
    assert legacy_skill.exists()
    assert list((settings.home / "migrations").rglob("legacy-agent.md"))

    agents = client.get("/api/agents?scope=project").json()["agents"]
    assert [item["id"] for item in agents] == ["legacy-agent"]
    assert agents[0]["path"] == str(store_agent)

    skills = client.get("/api/skills?projectId=" + project_id).json()["skills"]
    assert [item["dir"] for item in skills] == ["legacy-skill"]

    # The active project's store is materialised into the global OpenCode dir.
    assert (settings.home / "opencode" / "agents" / "legacy-agent.md").exists()
    assert (
        settings.home / "opencode" / "skills" / "legacy-skill" / "SKILL.md"
    ).exists()
    # ...but those copies are excluded from the global list.
    global_agents = client.get("/api/agents?scope=global").json()["agents"]
    assert global_agents == []
    global_skills = client.get("/api/skills").json()["skills"]
    assert [item for item in global_skills if item.get("origin") == "opencode"] == []


def test_switching_projects_swaps_overlay_and_restores_global_collision(tmp_path: Path):
    first = tmp_path / "project-1"
    second = tmp_path / "project-2"
    for base in (first, second):
        (base / ".opencode" / "agents").mkdir(parents=True)
        (base / "skills").mkdir(parents=True)

    _write_agent(first, "first-agent", "first body")
    _write_skill(first, "first-skill", "first skill")
    _write_agent(second, "second-agent", "second body")

    client, settings, _, projects = _setup(tmp_path, project_count=2)
    first_id, second_id = [item["id"] for item in projects]

    global_dir = settings.home / "opencode"
    collision = global_dir / "agents" / "second-agent.md"
    collision.write_text(
        "---\ndescription: user global\n---\n\nORIGINAL GLOBAL\n", encoding="utf-8"
    )

    state = client.get("/api/projects").json()
    assert state["activeProjectId"] == first_id
    assert (global_dir / "agents" / "first-agent.md").exists()
    assert "ORIGINAL GLOBAL" in collision.read_text(encoding="utf-8")

    switched = client.post("/api/projects/active", json={"projectId": second_id})
    assert switched.status_code == 200, switched.text
    assert switched.json()["reload"]["ok"] is True
    assert not (global_dir / "agents" / "first-agent.md").exists()
    assert not (global_dir / "skills" / "first-skill").exists()
    assert (global_dir / "agents" / "second-agent.md").exists()
    assert "second body" in (global_dir / "agents" / "second-agent.md").read_text(
        encoding="utf-8"
    )

    back = client.post("/api/projects/active", json={"projectId": first_id})
    assert back.status_code == 200
    assert "ORIGINAL GLOBAL" in collision.read_text(encoding="utf-8")
    assert (global_dir / "agents" / "first-agent.md").exists()


def test_removing_active_project_keeps_backup_and_switches_overlay(tmp_path: Path):
    first = tmp_path / "project-1"
    second = tmp_path / "project-2"
    for base in (first, second):
        (base / ".opencode" / "agents").mkdir(parents=True)
        (base / "skills").mkdir(parents=True)
    _write_agent(first, "first-agent", "first body")
    _write_agent(second, "second-agent", "second body")

    client, settings, _, projects = _setup(tmp_path, project_count=2)
    first_id, second_id = [item["id"] for item in projects]
    client.get("/api/projects")

    removed = client.delete(f"/api/projects/{first_id}")
    assert removed.status_code == 200, removed.text
    assert removed.json()["activeProjectId"] == second_id

    global_agents = settings.home / "opencode" / "agents"
    assert not (global_agents / "first-agent.md").exists()
    assert (global_agents / "second-agent.md").exists()
    # The project backup is intentionally kept even after removing the project.
    assert (
        settings.home / "projects" / first_id / "agents" / "first-agent.md"
    ).exists()


def test_new_project_agent_is_written_to_store_not_project(tmp_path: Path):
    project = tmp_path / "project-1"
    (project / ".opencode" / "agents").mkdir(parents=True)
    (project / "skills").mkdir(parents=True)
    client, settings, _, projects = _setup(tmp_path)
    project_id = projects[0]["id"]

    response = client.post(
        "/api/agents",
        json={
            "id": "new-project-agent",
            "scope": "project",
            "projectId": project_id,
            "description": "new",
            "mode": "primary",
            "body": "new project agent body with enough text.",
        },
    )
    assert response.status_code == 200, response.text

    store_file = settings.home / "projects" / project_id / "agents" / "new-project-agent.md"
    assert store_file.exists()
    assert not (project / ".opencode" / "agents" / "new-project-agent.md").exists()
    assert (settings.home / "opencode" / "agents" / "new-project-agent.md").exists()


def test_settings_config_dir_change_moves_overlay(tmp_path: Path, monkeypatch):
    client, settings, opencode, projects = _setup(tmp_path)
    project_id = projects[0]["id"]
    store_agent = settings.home / "projects" / project_id / "agents" / "demo.md"
    store_agent.parent.mkdir(parents=True, exist_ok=True)
    store_agent.write_text(
        "---\ndescription: demo\n---\n\nBODY\n", encoding="utf-8"
    )
    opencode.activate_project(project_id, adopt=False)
    old_global = settings.home / "opencode" / "agents" / "demo.md"
    assert old_global.exists()

    monkeypatch.setattr(
        "agentboard.services.opencode.run_cli",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("no cli")),
    )
    new_dir = tmp_path / "new-opencode"
    new_dir.mkdir()

    response = client.put(
        "/api/settings", json={"opencodeConfigDir": str(new_dir.resolve())}
    )

    assert response.status_code == 200, response.text
    assert response.json()["settings"]["opencodeConfigDir"] == str(new_dir.resolve())
    assert not old_global.exists()
    assert (new_dir / "agents" / "demo.md").exists()


def test_overlay_backup_is_listed_and_restored_when_orphaned(tmp_path: Path):
    client, settings, opencode, _ = _setup(tmp_path)
    backup = (
        settings.home
        / "overlay-backups"
        / "20260101-000000-000000"
        / "agents"
        / "orphan.md"
    )
    backup.parent.mkdir(parents=True)
    backup.write_text("ORPHAN BODY\n", encoding="utf-8")

    listed = client.get("/api/history/overlay")
    assert listed.status_code == 200, listed.text
    items = listed.json()["items"]
    assert len(items) == 1
    assert items[0]["rel"] == "orphan.md"

    restored = client.post(f"/api/history/overlay/{items[0]['id']}/restore")
    assert restored.status_code == 200, restored.text
    target = settings.home / "opencode" / "agents" / "orphan.md"
    assert target.read_text(encoding="utf-8") == "ORPHAN BODY\n"


def test_history_rollback_reapplies_active_project_overlay(tmp_path: Path):
    client, settings, opencode, projects = _setup(tmp_path)
    project_id = projects[0]["id"]

    store_agent = settings.home / "projects" / project_id / "agents" / "demo.md"
    store_agent.parent.mkdir(parents=True, exist_ok=True)
    store_agent.write_text(
        "---\ndescription: demo\n---\n\nOLD BODY\n", encoding="utf-8"
    )
    opencode.activate_project(project_id, adopt=False)

    global_agent = settings.home / "opencode" / "agents" / "demo.md"
    assert "OLD BODY" in global_agent.read_text(encoding="utf-8")

    backup = client.app.state.backups.snapshot(
        [store_agent], "save-agent", f"{project_id}:demo"
    )
    store_agent.write_text(
        "---\ndescription: demo\n---\n\nNEW BODY\n", encoding="utf-8"
    )
    opencode.activate_project(project_id, adopt=False)
    assert "NEW BODY" in global_agent.read_text(encoding="utf-8")

    response = client.post(f"/api/history/{backup['id']}/rollback")

    assert response.status_code == 200, response.text
    assert "OLD BODY" in store_agent.read_text(encoding="utf-8")
    assert "OLD BODY" in global_agent.read_text(encoding="utf-8")