from pathlib import Path
import time

from fastapi.testclient import TestClient

from agentboard.app import create_app
from agentboard.config import Settings


def _client(tmp_path: Path):
    home = tmp_path / "home"
    settings = Settings(home=home)
    project = tmp_path / "project"
    project.mkdir()
    item = settings.add_project(str(project), "项目")
    app = create_app(settings)
    opencode = app.state.opencode
    opencode._paths = {"config": str(home / "opencode")}
    opencode._paths_at = time.time()
    opencode.reload = lambda *args, **kwargs: {"ok": True, "output": "stub"}  # type: ignore
    opencode._agent_visible = lambda *args: True  # type: ignore
    return (
        TestClient(app, headers={"x-agentboard-token": settings.token}),
        settings,
        item,
    )


def _write_project_agent(project: Path, name: str, body: str) -> Path:
    path = project / ".opencode" / "agents" / f"{name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"---\ndescription: {name}\nmode: primary\n---\n\n{body}\n",
        encoding="utf-8",
    )
    return path


def test_preview_reports_modified_and_apply_respects_overwrite(tmp_path: Path):
    client, settings, project = _client(tmp_path)
    base = Path(project["path"])
    source = _write_project_agent(base, "demo", "PROJECT VERSION")

    # First read performs the one-time adoption while the store is empty.
    client.get("/api/projects")
    store = settings.home / "projects" / project["id"] / "agents" / "demo.md"
    store.write_text(
        "---\ndescription: demo\nmode: primary\n---\n\nBOARD VERSION\n",
        encoding="utf-8",
    )

    preview = client.post(
        "/api/projects/sync/preview", json={"projectId": project["id"]}
    )
    assert preview.status_code == 200, preview.text
    data = preview.json()
    assert data["counts"]["modified"] == 1
    assert any(item["status"] == "modified" for item in data["changes"])

    skipped = client.post(
        "/api/projects/sync",
        json={"projectId": project["id"], "overwrite": False, "prune": False},
    )
    assert skipped.status_code == 200, skipped.text
    assert skipped.json()["counts"]["modified"] == 0
    assert skipped.json()["counts"]["skipped"] == 1
    assert "BOARD VERSION" in store.read_text(encoding="utf-8")

    applied = client.post(
        "/api/projects/sync",
        json={"projectId": project["id"], "overwrite": True, "prune": False},
    )
    assert applied.status_code == 200, applied.text
    assert applied.json()["counts"]["modified"] == 1
    assert "PROJECT VERSION" in store.read_text(encoding="utf-8")
    assert source.exists()


def test_sync_registers_restorable_history_backup(tmp_path: Path):
    client, settings, project = _client(tmp_path)
    base = Path(project["path"])
    _write_project_agent(base, "demo", "PROJECT VERSION")
    _write_project_agent(base, "new-agent", "NEW VERSION")
    client.get("/api/projects")
    store_root = settings.home / "projects" / project["id"] / "agents"
    (store_root / "demo.md").write_text(
        "---\ndescription: demo\nmode: primary\n---\n\nBOARD VERSION\n",
        encoding="utf-8",
    )
    (store_root / "new-agent.md").unlink()

    applied = client.post(
        "/api/projects/sync",
        json={"projectId": project["id"], "overwrite": True, "prune": False},
    )
    assert applied.status_code == 200, applied.text
    backup_id = applied.json()["backupId"]
    assert backup_id
    assert "PROJECT VERSION" in (store_root / "demo.md").read_text(encoding="utf-8")
    assert (store_root / "new-agent.md").exists()

    history = client.get("/api/history").json()["backups"]
    entry = next(item for item in history if item["id"] == backup_id)
    assert entry["op"] == "sync-import"

    rolled = client.post(f"/api/history/{backup_id}/rollback")
    assert rolled.status_code == 200, rolled.text
    assert "BOARD VERSION" in (store_root / "demo.md").read_text(encoding="utf-8")
    assert not (store_root / "new-agent.md").exists()


def test_startup_does_not_overwrite_existing_store(tmp_path: Path):
    client, settings, project = _client(tmp_path)
    base = Path(project["path"])
    _write_project_agent(base, "demo", "PROJECT VERSION")
    store = settings.home / "projects" / project["id"] / "agents" / "demo.md"
    store.parent.mkdir(parents=True, exist_ok=True)
    store.write_text(
        "---\ndescription: demo\nmode: primary\n---\n\nBOARD VERSION\n",
        encoding="utf-8",
    )

    client.get("/api/projects")
    assert "BOARD VERSION" in store.read_text(encoding="utf-8")


def test_prune_only_removes_store_entries_and_keeps_previous_backup(tmp_path: Path):
    client, settings, project = _client(tmp_path)
    store = settings.home / "projects" / project["id"] / "agents" / "orphan.md"
    store.parent.mkdir(parents=True, exist_ok=True)
    store.write_text(
        "---\ndescription: orphan\nmode: primary\n---\n\nORPHAN\n",
        encoding="utf-8",
    )

    client.get("/api/projects")
    preview = client.post(
        "/api/projects/sync/preview", json={"projectId": project["id"]}
    ).json()
    assert preview["counts"]["deleted"] == 1

    dry = client.post(
        "/api/projects/sync",
        json={"projectId": project["id"], "overwrite": True, "prune": False},
    ).json()
    assert dry["counts"]["deleted"] == 0
    assert store.exists()

    applied = client.post(
        "/api/projects/sync",
        json={"projectId": project["id"], "overwrite": True, "prune": True},
    ).json()
    assert applied["counts"]["deleted"] == 1
    assert not store.exists()
    previous = Path(applied["backupDir"]) / "previous" / "agents" / "orphan.md"
    assert previous.exists()