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
    opencode.generation_jobs = None  # type: ignore[assignment]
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
        "---\ndescription: board description\nmode: primary\n---\n\nBOARD VERSION\n",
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
    text = store.read_text(encoding="utf-8")
    # Only the description is imported; the body waits for AI regeneration.
    assert 'description: "demo"' in text
    assert "board description" not in text
    assert "BOARD VERSION" in text
    assert "PROJECT VERSION" not in text
    assert applied.json()["pendingGenerations"][0]["name"] == "demo.md"
    assert source.exists()


def test_preview_treats_body_only_change_as_same(tmp_path: Path):
    client, settings, project = _client(tmp_path)
    base = Path(project["path"])
    _write_project_agent(base, "demo", "PROJECT VERSION")
    client.get("/api/projects")
    store = settings.home / "projects" / project["id"] / "agents" / "demo.md"
    store.write_text(
        "---\ndescription: demo\nmode: primary\n---\n\nBOARD VERSION\n",
        encoding="utf-8",
    )

    preview = client.post(
        "/api/projects/sync/preview", json={"projectId": project["id"]}
    ).json()
    assert preview["counts"]["same"] == 1
    assert preview["hasChanges"] is False


def test_agent_without_description_falls_back_to_file_copy(tmp_path: Path):
    client, settings, project = _client(tmp_path)
    source = Path(project["path"]) / ".opencode" / "agents" / "demo.md"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text("---\nmode: primary\n---\n\nPROJECT BODY\n", encoding="utf-8")
    store = settings.home / "projects" / project["id"] / "agents" / "demo.md"
    store.parent.mkdir(parents=True, exist_ok=True)
    store.write_text(
        "---\ndescription: board\nmode: primary\n---\n\nBOARD BODY\n",
        encoding="utf-8",
    )
    client.get("/api/projects")

    preview = client.post(
        "/api/projects/sync/preview", json={"projectId": project["id"]}
    ).json()
    assert preview["counts"]["modified"] == 1

    applied = client.post(
        "/api/projects/sync",
        json={"projectId": project["id"], "overwrite": True, "prune": False},
    ).json()
    assert applied["counts"]["modified"] == 1
    assert applied["pendingGenerations"] == []
    assert "PROJECT BODY" in store.read_text(encoding="utf-8")


def test_unreadable_description_is_skipped_and_store_kept(tmp_path: Path):
    client, settings, project = _client(tmp_path)
    base = Path(project["path"])
    source = base / ".opencode" / "agents" / "demo.md"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(
        "---\ndescription: " + "\ufffd" * 24 + "\nmode: primary\n---\n\nPROJECT BODY\n",
        encoding="utf-8",
    )
    store = settings.home / "projects" / project["id"] / "agents" / "demo.md"
    store.parent.mkdir(parents=True, exist_ok=True)
    store.write_text(
        "---\ndescription: board description\nmode: primary\n---\n\nBOARD VERSION\n",
        encoding="utf-8",
    )
    client.get("/api/projects")

    preview = client.post(
        "/api/projects/sync/preview", json={"projectId": project["id"]}
    ).json()
    assert preview["counts"]["unreadable"] == 1

    applied = client.post(
        "/api/projects/sync",
        json={"projectId": project["id"], "overwrite": True, "prune": False},
    ).json()
    assert applied["counts"]["skipped"] == 1
    assert applied["skippedDescriptions"][0]["name"] == "demo.md"
    text = store.read_text(encoding="utf-8")
    assert "board description" in text
    assert "BOARD VERSION" in text


class _StubJobs:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    def start(self, kind: str, payload: dict) -> dict:
        self.calls.append((kind, payload))
        return {"id": f"job-{len(self.calls)}"}


def test_sync_starts_background_regeneration_job(tmp_path: Path):
    client, settings, project = _client(tmp_path)
    _write_project_agent(Path(project["path"]), "demo", "PROJECT VERSION")
    client.get("/api/projects")
    store = settings.home / "projects" / project["id"] / "agents" / "demo.md"
    store.write_text(
        "---\ndescription: board description\nmode: primary\n---\n\nBOARD VERSION\n",
        encoding="utf-8",
    )
    jobs = _StubJobs()
    client.app.state.opencode.generation_jobs = jobs

    applied = client.post(
        "/api/projects/sync",
        json={"projectId": project["id"], "overwrite": True, "prune": False},
    ).json()

    assert applied["pendingGenerations"][0]["jobId"] == "job-1"
    assert jobs.calls[0][0] == "agent_sync"
    assert jobs.calls[0][1]["target"].endswith("demo.md")


def test_sync_job_status_route(tmp_path: Path):
    client, _settings, _project = _client(tmp_path)
    from agentboard.services.generation_jobs import GenerationJob

    job = GenerationJob(id="job-status", kind="agent_sync")
    client.app.state.generation_jobs._jobs[job.id] = job  # type: ignore[attr-defined]

    response = client.get("/api/projects/sync/jobs/job-status")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "running"

    batch = client.get("/api/projects/sync/jobs?ids=job-status,missing").json()
    assert [item["id"] for item in batch["jobs"]] == ["job-status"]
    assert "prompt" not in batch["jobs"][0]


def test_generated_agent_body_is_written_back(tmp_path: Path):
    client, settings, project = _client(tmp_path)
    store = settings.home / "projects" / project["id"] / "agents" / "demo.md"
    store.parent.mkdir(parents=True, exist_ok=True)
    store.write_text(
        "---\ndescription: old\nmode: primary\n---\n\nOLD BODY\n",
        encoding="utf-8",
    )
    opencode = client.app.state.opencode
    opencode._schedule_sync_refresh = lambda *_: None  # type: ignore[assignment]
    opencode.generate_agent_markdown = lambda *_args, **_kwargs: {  # type: ignore[assignment]
        "ok": True,
        "markdown": "GENERATED BODY",
        "skills": [],
        "warnings": [],
        "log": {},
    }

    result = opencode.generate_synced_agent(
        {
            "projectId": project["id"],
            "name": "demo.md",
            "target": str(store),
            "description": "new description",
            "descriptionZh": "",
            "meta": {"description": "old", "mode": "primary"},
            "body": "OLD BODY",
            "skills": [],
        }
    )

    assert result["ok"] is True
    text = store.read_text(encoding="utf-8")
    assert 'description: "new description"' in text
    assert "GENERATED BODY" in text
    assert "OLD BODY" not in text


def test_generated_skill_body_is_written_back(tmp_path: Path):
    client, settings, project = _client(tmp_path)
    store = settings.home / "projects" / project["id"] / "skills" / "demo" / "SKILL.md"
    store.parent.mkdir(parents=True, exist_ok=True)
    store.write_text(
        "---\nname: demo\ndescription: old\n---\n\nOLD BODY\n",
        encoding="utf-8",
    )
    opencode = client.app.state.opencode
    opencode._schedule_sync_refresh = lambda *_: None  # type: ignore[assignment]
    opencode.generate_skill_markdown = lambda *_args, **_kwargs: {  # type: ignore[assignment]
        "ok": True,
        "markdown": "GENERATED BODY",
        "warnings": [],
        "log": {},
    }

    result = opencode.generate_synced_skill(
        {
            "projectId": project["id"],
            "name": "demo",
            "target": str(store),
            "description": "new description",
            "descriptionZh": "",
            "meta": {"name": "demo", "description": "old"},
            "body": "OLD BODY",
        }
    )

    assert result["ok"] is True
    text = store.read_text(encoding="utf-8")
    assert "description: new description" in text
    assert "GENERATED BODY" in text
    assert "OLD BODY" not in text


def test_skill_sync_updates_description_and_keeps_body(tmp_path: Path):
    client, settings, project = _client(tmp_path)
    source_dir = Path(project["path"]) / "skills" / "demo"
    source_dir.mkdir(parents=True)
    (source_dir / "SKILL.md").write_text(
        "---\nname: demo\ndescription: project skill\n---\n\nPROJECT BODY\n",
        encoding="utf-8",
    )
    (source_dir / "run.mjs").write_text("console.log('ok')\n", encoding="utf-8")

    store_dir = settings.home / "projects" / project["id"] / "skills" / "demo"
    store_dir.mkdir(parents=True)
    (store_dir / "SKILL.md").write_text(
        "---\nname: demo\ndescription: board skill\n---\n\nBOARD BODY\n",
        encoding="utf-8",
    )
    client.get("/api/projects")

    preview = client.post(
        "/api/projects/sync/preview", json={"projectId": project["id"]}
    ).json()
    assert preview["counts"]["modified"] == 1

    applied = client.post(
        "/api/projects/sync",
        json={"projectId": project["id"], "overwrite": True, "prune": False},
    ).json()
    assert applied["counts"]["modified"] == 1
    assert applied["pendingGenerations"][0]["kind"] == "skills"
    assert (store_dir / "run.mjs").is_file()
    text = (store_dir / "SKILL.md").read_text(encoding="utf-8")
    assert "description: project skill" in text
    assert "BOARD BODY" in text
    assert "PROJECT BODY" not in text


def test_sync_registers_restorable_history_backup(tmp_path: Path):
    client, settings, project = _client(tmp_path)
    base = Path(project["path"])
    _write_project_agent(base, "demo", "PROJECT VERSION")
    _write_project_agent(base, "new-agent", "NEW VERSION")
    client.get("/api/projects")
    store_root = settings.home / "projects" / project["id"] / "agents"
    (store_root / "demo.md").write_text(
        "---\ndescription: board description\nmode: primary\n---\n\nBOARD VERSION\n",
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
    demo_text = (store_root / "demo.md").read_text(encoding="utf-8")
    assert 'description: "demo"' in demo_text
    assert "board description" not in demo_text
    assert "BOARD VERSION" in demo_text
    assert (store_root / "new-agent.md").exists()

    history = client.get("/api/history").json()["backups"]
    entry = next(item for item in history if item["id"] == backup_id)
    assert entry["op"] == "sync-import"

    rolled = client.post(f"/api/history/{backup_id}/rollback")
    assert rolled.status_code == 200, rolled.text
    assert "BOARD VERSION" in (store_root / "demo.md").read_text(encoding="utf-8")
    assert not (store_root / "new-agent.md").exists()


def test_initial_adoption_copies_clean_files_without_ai(tmp_path: Path):
    client, settings, project = _client(tmp_path)
    _write_project_agent(Path(project["path"]), "demo", "PROJECT VERSION")

    client.get("/api/projects")

    store = settings.home / "projects" / project["id"] / "agents" / "demo.md"
    assert "PROJECT VERSION" in store.read_text(encoding="utf-8")


def test_initial_adoption_skips_garbled_description(tmp_path: Path):
    client, settings, project = _client(tmp_path)
    source = Path(project["path"]) / ".opencode" / "agents" / "demo.md"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(
        "---\ndescription: " + "\ufffd" * 24 + "\nmode: primary\n---\n\nPROJECT BODY\n",
        encoding="utf-8",
    )

    client.get("/api/projects")

    store = settings.home / "projects" / project["id"] / "agents" / "demo.md"
    assert not store.exists()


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