from pathlib import Path
import time

from fastapi.testclient import TestClient

from agentboard.app import create_app
from agentboard.config import Settings


def _client(tmp_path: Path, *, project_count: int = 2):
    home = tmp_path / "home"
    settings = Settings(home=home)
    projects = []
    for index in range(project_count):
        path = tmp_path / f"project-{index + 1}"
        path.mkdir()
        projects.append(settings.add_project(str(path), f"项目 {index + 1}"))
    app = create_app(settings)
    opencode = app.state.opencode
    opencode._paths = {"config": str(home / "opencode")}
    opencode._paths_at = time.time()
    opencode.reload = lambda *args, **kwargs: {"ok": True, "output": "stub"}  # type: ignore
    opencode._agent_visible = lambda *args: True  # type: ignore
    return TestClient(app, headers={"x-agentboard-token": settings.token}), settings, projects


def test_projects_crud_and_activation(tmp_path: Path):
    client, settings, projects = _client(tmp_path)
    first, second = projects

    state = client.get("/api/projects").json()
    assert state["activeProjectId"] == first["id"]
    assert [item["name"] for item in state["projects"]] == ["项目 1", "项目 2"]
    assert all(item["exists"] for item in state["projects"])

    third_dir = tmp_path / "project-3"
    third_dir.mkdir()
    created = client.post("/api/projects", json={"path": str(third_dir)})
    assert created.status_code == 200, created.text
    third = created.json()["project"]
    assert created.json()["activeProjectId"] == first["id"]

    activated = client.post("/api/projects/active", json={"projectId": third["id"]})
    assert activated.status_code == 200
    assert activated.json()["activeProjectId"] == third["id"]
    assert activated.json()["projects"][0]["id"] == third["id"]
    assert activated.json()["reload"]["ok"] is True

    renamed = client.put(f"/api/projects/{second['id']}", json={"name": "改名项目"})
    assert renamed.status_code == 200
    assert any(item["name"] == "改名项目" for item in renamed.json()["projects"])

    removed = client.delete(f"/api/projects/{third['id']}")
    assert removed.status_code == 200
    assert removed.json()["activeProjectId"] == first["id"]
    assert len(removed.json()["projects"]) == 2

    duplicate = client.post("/api/projects", json={"path": str(tmp_path / "project-1")})
    assert duplicate.status_code == 400
    assert "已存在" in duplicate.json()["detail"]

    missing = client.post("/api/projects", json={"path": str(tmp_path / "missing")})
    assert missing.status_code == 400
    assert "不存在" in missing.json()["detail"]

    # The registry survives a reload with stable ids and the active project.
    reloaded = Settings(home=settings.home)
    assert reloaded.active_project_id == first["id"]
    assert len(reloaded.projects) == 2


def test_legacy_project_root_is_migrated_once(tmp_path: Path):
    home = tmp_path / "home"
    home.mkdir()
    project = tmp_path / "legacy"
    project.mkdir()
    (home / "config.json").write_text(
        f'{{"projectRoot": "{str(project).replace(chr(92), "/")}"}}',
        encoding="utf-8",
    )

    settings = Settings(home=home)
    assert [item["path"] for item in settings.projects] == [str(project.resolve())]
    assert settings.active_project_id == settings.projects[0]["id"]
    assert settings.data["projectRoot"] == ""

    settings.remove_project(settings.projects[0]["id"])
    restarted = Settings(home=home)
    assert restarted.projects == []
    assert restarted.active_project_id == ""


def test_pick_folder_route_is_not_shadowed(tmp_path: Path, monkeypatch):
    client, _, _ = _client(tmp_path)
    monkeypatch.setattr(
        "agentboard.api.projects._pick_with_pywebview", lambda: str(tmp_path)
    )
    response = client.post("/api/projects/pick", json={})
    assert response.status_code == 200, response.text
    assert response.json()["path"] == str(tmp_path.resolve())


def test_sync_all_projects_moves_project_files_to_store(tmp_path: Path):
    client, settings, projects = _client(tmp_path, project_count=1)
    project = Path(projects[0]["path"])
    (project / ".opencode" / "agents").mkdir(parents=True, exist_ok=True)
    (project / "skills").mkdir(parents=True, exist_ok=True)
    agent = project / ".opencode" / "agents" / "sync-agent.md"
    agent.write_text(
        "---\ndescription: sync agent\nmode: primary\n---\n\n同步测试\n", encoding="utf-8"
    )
    skill = project / "skills" / "sync-skill" / "SKILL.md"
    skill.parent.mkdir(parents=True, exist_ok=True)
    skill.write_text(
        "---\nname: sync-skill\ndescription: sync skill\n---\n\n同步测试\n",
        encoding="utf-8",
    )

    response = client.post("/api/projects/sync")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["agents"] == 1
    assert data["skills"] == 1
    assert data["projects"][0]["ok"] is True
    assert agent.exists()
    assert skill.exists()

    project_id = projects[0]["id"]
    store_agent = settings.home / "projects" / project_id / "agents" / "sync-agent.md"
    store_skill = (
        settings.home / "projects" / project_id / "skills" / "sync-skill" / "SKILL.md"
    )
    assert store_agent.exists()
    assert store_skill.exists()
    assert Path(data["backupDir"]).is_dir()
    assert (Path(data["backupDir"]) / project_id / "agents" / "sync-agent.md").exists()

    # Active project overlay is refreshed after sync.
    assert (settings.home / "opencode" / "agents" / "sync-agent.md").exists()
    assert (
        settings.home / "opencode" / "skills" / "sync-skill" / "SKILL.md"
    ).exists()


def test_same_agent_id_is_scoped_per_project(tmp_path: Path):
    client, _, projects = _client(tmp_path)
    first, second = projects

    for project in (first, second):
        response = client.post(
            "/api/agents",
            json={
                "id": "shared-agent",
                "scope": "project",
                "projectId": project["id"],
                "description": project["name"],
                "mode": "primary",
                "body": f"来自 {project['name']} 的 Agent。",
            },
        )
        assert response.status_code == 200, response.text

    listed = client.get("/api/agents?scope=project").json()["agents"]
    assert len(listed) == 2
    assert {item["projectId"] for item in listed} == {first["id"], second["id"]}

    filtered = client.get(f"/api/agents?projectId={second['id']}").json()["agents"]
    assert len(filtered) == 1
    assert filtered[0]["projectName"] == "项目 2"

    detail = client.get(
        f"/api/agents/shared-agent?scope=project&projectId={first['id']}"
    ).json()
    assert "项目 1" in detail["body"]

    deleted = client.delete(
        f"/api/agents/shared-agent?scope=project&projectId={second['id']}"
    )
    assert deleted.status_code == 200
    remaining = client.get("/api/agents?scope=project").json()["agents"]
    assert [item["projectId"] for item in remaining] == [first["id"]]


def test_same_skill_dir_is_scoped_per_project(tmp_path: Path):
    client, _, projects = _client(tmp_path)
    first, second = projects

    for project in (first, second):
        response = client.post(
            "/api/skills",
            json={
                "dir": "shared-skill",
                "descriptionZh": f"{project['name']} 的技能",
                "body": f"## {project['name']}",
                "scope": "project",
                "projectId": project["id"],
            },
        )
        assert response.status_code == 200, response.text

    listed = client.get("/api/skills").json()["skills"]
    project_skills = [item for item in listed if item["dir"] == "shared-skill"]
    assert len(project_skills) == 2
    assert {item["projectId"] for item in project_skills} == {first["id"], second["id"]}

    filtered = client.get(f"/api/skills?projectId={second['id']}").json()["skills"]
    assert len(filtered) == 1
    assert filtered[0]["descriptionZh"] == "项目 2 的技能"