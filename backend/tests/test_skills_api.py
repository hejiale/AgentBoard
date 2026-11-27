from contextlib import contextmanager
import time
from pathlib import Path

from fastapi.testclient import TestClient

from agentboard.app import create_app
from agentboard.config import Settings
from agentboard.services.opencode import OpenCodeService
from agentboard.services.skills import FetchedSkill


def _app(tmp_path: Path, *, with_project: bool = True):
    home = tmp_path / "home"
    settings = Settings(home=home)
    if with_project:
        project = tmp_path / "bw-web"
        (project / "skills").mkdir(parents=True)
        settings.update({"projectRoot": str(project)})
    app = create_app(settings)
    opencode: OpenCodeService = app.state.opencode
    opencode._models = []
    opencode._paths = {"config": str(home / "opencode")}
    opencode._paths_at = time.time()
    opencode.reload = lambda *args, **kwargs: {"ok": True, "output": "stub"}  # type: ignore[method-assign]
    return app, settings, opencode


def test_create_global_skill_and_read_description_zh(tmp_path: Path):
    app, settings, _ = _app(tmp_path)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})

    response = client.post(
        "/api/skills",
        json={
            "dir": "demo-skill",
            "name": "Demo Skill",
            "description": "Use this when demoing.",
            "descriptionZh": "演示用的 Skill。",
            "body": "按步骤执行演示流程。",
            "scope": "global",
        },
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["skill"]["scope"] == "global"
    assert payload["skill"]["descriptionZh"] == "演示用的 Skill。"

    target = settings.home / "opencode" / "skills" / "demo-skill" / "SKILL.md"
    text = target.read_text(encoding="utf-8")
    assert "name: Demo Skill" in text
    assert "description_zh: 演示用的 Skill。" in text
    assert "按步骤执行演示流程。" in text

    listed = client.get("/api/skills").json()["skills"]
    assert len(listed) == 1
    assert listed[0]["descriptionZh"] == "演示用的 Skill。"


def test_create_project_skill_uses_project_skills_dir(tmp_path: Path):
    app, settings, _ = _app(tmp_path)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})

    response = client.post(
        "/api/skills",
        json={
            "dir": "project-skill",
            "descriptionZh": "项目级技能。",
            "body": "只在项目里使用。",
            "scope": "project",
        },
    )

    assert response.status_code == 200, response.text
    target = (
        settings.home
        / "projects"
        / settings.active_project_id
        / "skills"
        / "project-skill"
        / "SKILL.md"
    )
    assert target.exists()
    assert "项目级技能。" in target.read_text(encoding="utf-8")


def test_create_requires_project_dir(tmp_path: Path):
    app, settings, _ = _app(tmp_path, with_project=False)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})

    response = client.post(
        "/api/skills",
        json={"dir": "x", "descriptionZh": "x", "body": "x", "scope": "project"},
    )

    assert response.status_code == 400
    assert "项目目录" in response.json()["detail"]


def test_create_rejects_existing_skill(tmp_path: Path):
    app, settings, _ = _app(tmp_path)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})
    payload = {"dir": "dup", "descriptionZh": "重复", "body": "内容", "scope": "global"}

    assert client.post("/api/skills", json=payload).status_code == 200
    duplicate = client.post("/api/skills", json=payload)
    assert duplicate.status_code == 400
    assert "已存在" in duplicate.json()["detail"]


def test_import_skill_copies_directory_and_sets_description_zh(tmp_path: Path, monkeypatch):
    app, settings, opencode = _app(tmp_path)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})

    source = tmp_path / "downloaded" / "remote-skill"
    (source / "references").mkdir(parents=True)
    (source / "SKILL.md").write_text(
        "---\nname: Remote Skill\ndescription: Imported from remote.\n---\n\nDo the thing.\n",
        encoding="utf-8",
    )
    (source / "references" / "notes.md").write_text("notes\n", encoding="utf-8")

    @contextmanager
    def fake_remote(url: str, subpath: str | None = None):
        yield FetchedSkill(
            root=source,
            source=url,
            name="Remote Skill",
            description="Imported from remote.",
        )

    monkeypatch.setattr("agentboard.services.opencode.remote_skill", fake_remote)

    response = client.post(
        "/api/skills/import",
        json={
            "url": "https://github.com/example/skills/tree/main/remote-skill",
            "scope": "project",
            "descriptionZh": "远程导入的技能。",
        },
    )

    assert response.status_code == 200, response.text
    result = response.json()["skill"]
    assert result["dir"] == "remote-skill"
    assert result["descriptionZh"] == "远程导入的技能。"

    target = (
        settings.home
        / "projects"
        / settings.active_project_id
        / "skills"
        / "remote-skill"
    )
    assert (target / "references" / "notes.md").read_text(encoding="utf-8") == "notes\n"
    assert "description_zh: 远程导入的技能。" in (target / "SKILL.md").read_text(
        encoding="utf-8"
    )