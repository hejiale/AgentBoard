import json
import subprocess
import time
from pathlib import Path

from fastapi.testclient import TestClient

from agentboard.app import create_app
from agentboard.config import Settings
from agentboard.services.cloud_backup import push_agents_skills_backup
from agentboard.services.opencode import OpenCodeService


def _git(args: list[str], cwd: Path) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return result.stdout.strip()


def _push(settings: Settings, config_dir: Path, remote: Path) -> dict:
    last_error: ValueError | None = None
    for _ in range(2):
        try:
            return push_agents_skills_backup(
                settings, config_dir, remote=str(remote), timeout=60
            )
        except ValueError as exc:
            # Windows AV / DLP can briefly lock freshly written git objects.
            if "Permission denied" not in str(exc):
                raise
            last_error = exc
    assert last_error is not None
    raise last_error


def _make_bare_remote(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "init", "--bare", "-q", "-b", "main", str(path)],
        check=True,
        capture_output=True,
        text=True,
    )
    return path


def _seed(tmp_path: Path) -> tuple[Settings, Path, str]:
    project = tmp_path / "bw-web"
    project.mkdir()
    settings = Settings(home=tmp_path / "home")
    settings.update({"projectRoot": str(project)})
    project_id = settings.active_project_id

    config_dir = tmp_path / "opencode"
    (config_dir / "agents").mkdir(parents=True)
    (config_dir / "agents" / "demo-agent.md").write_text(
        "---\ndescription: demo\n---\n# Demo\n", encoding="utf-8"
    )
    (config_dir / "agents" / "demo-agent.agentboard.json").write_text(
        '{"owner": "tester"}\n', encoding="utf-8"
    )
    skill_dir = config_dir / "skills" / "demo-skill"
    (skill_dir / "scripts").mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text("# Demo skill\n", encoding="utf-8")
    (skill_dir / "scripts" / "run.mjs").write_text("console.log('ok')\n", encoding="utf-8")
    (skill_dir / ".env.local").write_text("TOKEN=secret\n", encoding="utf-8")
    (skill_dir / ".env.example").write_text("TOKEN=example\n", encoding="utf-8")
    (skill_dir / "node_modules").mkdir()
    (skill_dir / "node_modules" / "dep.js").write_text("x\n", encoding="utf-8")
    (skill_dir / "debug.log").write_text("log\n", encoding="utf-8")

    store = settings.home / "projects" / project_id
    (store / "agents").mkdir(parents=True)
    (store / "agents" / "project-agent.md").write_text(
        "---\ndescription: project\n---\n# Project\n", encoding="utf-8"
    )
    (store / "skills" / "project-skill").mkdir(parents=True)
    (store / "skills" / "project-skill" / "SKILL.md").write_text(
        "# Project skill\n", encoding="utf-8"
    )
    return settings, config_dir, project_id


def test_push_creates_snapshot_and_pushes_to_remote(tmp_path: Path):
    settings, config_dir, project_id = _seed(tmp_path)
    remote = _make_bare_remote(tmp_path / "agentBackup.git")

    result = _push(settings, config_dir, remote)

    assert result["ok"] is True
    assert result["changed"] is True
    assert result["pushed"] is True
    assert result["counts"]["agents"] == 2
    assert result["counts"]["skills"] == 2
    assert result["counts"]["projects"] == 1
    assert result["branch"] == "main"
    commit = result["commit"]
    assert commit

    names = set(
        _git(
            ["--git-dir", str(remote), "ls-tree", "-r", "--name-only", "main"],
            tmp_path,
        ).splitlines()
    )
    assert "agents/demo-agent.md" in names
    assert "agents/demo-agent.agentboard.json" in names
    assert "skills/demo-skill/SKILL.md" in names
    assert "skills/demo-skill/scripts/run.mjs" in names
    assert "skills/demo-skill/.env.example" in names
    assert "skills/demo-skill/.env.local" not in names
    assert not any(name.startswith("skills/demo-skill/node_modules/") for name in names)
    assert "skills/demo-skill/debug.log" not in names
    assert f"projects/{project_id}/agents/project-agent.md" in names
    assert f"projects/{project_id}/skills/project-skill/SKILL.md" in names

    manifest = json.loads(
        _git(["--git-dir", str(remote), "show", "main:manifest.json"], tmp_path)
    )
    assert manifest["counts"]["agents"] == 2
    assert manifest["projects"][0]["id"] == project_id
    assert manifest["projects"][0]["name"] == "bw-web"
    readme = _git(["--git-dir", str(remote), "show", "main:README.md"], tmp_path)
    assert "AgentBoard Cloud Backup" in readme

    again = _push(settings, config_dir, remote)
    assert again["ok"] is True
    assert again["changed"] is False
    assert again["pushed"] is False
    assert again["commit"] == commit

    (config_dir / "agents" / "demo-agent.md").write_text(
        "---\ndescription: demo v2\n---\n# Demo\n", encoding="utf-8"
    )
    third = _push(settings, config_dir, remote)
    assert third["changed"] is True
    assert third["pushed"] is True
    assert third["commit"] != commit
    log = _git(["--git-dir", str(remote), "log", "--oneline", "main"], tmp_path)
    assert len(log.splitlines()) == 2


def test_cloud_backup_endpoint(tmp_path: Path, monkeypatch):
    settings, config_dir, project_id = _seed(tmp_path)
    remote = _make_bare_remote(tmp_path / "agentBackup.git")
    monkeypatch.setenv("AGENTBOARD_BACKUP_REMOTE", str(remote))
    app = create_app(settings)
    opencode: OpenCodeService = app.state.opencode
    opencode._models = []
    opencode._paths = {"config": str(config_dir)}
    opencode._paths_at = time.time()
    client = TestClient(app, headers={"x-agentboard-token": settings.token})

    response = client.post("/api/cloud-backup")

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["ok"] is True
    assert data["pushed"] is True
    assert data["counts"]["agents"] == 2
    assert data["counts"]["skills"] == 2
    assert data["counts"]["projects"] == 1

    auth = client.post("/api/cloud-backup", headers={"x-agentboard-token": "bad"})
    assert auth.status_code == 401
    assert project_id
