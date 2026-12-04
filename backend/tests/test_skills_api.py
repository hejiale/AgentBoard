import json
import subprocess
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

    listed = [
        item
        for item in client.get("/api/skills").json()["skills"]
        if item.get("origin") != "agents"
    ]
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


def test_delete_project_and_global_skill(tmp_path: Path):
    app, settings, _ = _app(tmp_path)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})
    project_id = settings.active_project_id
    payload = {
        "dir": "to-delete",
        "descriptionZh": "删除测试",
        "body": "删除测试正文",
        "scope": "project",
        "projectId": project_id,
    }
    created = client.post("/api/skills", json=payload)
    assert created.status_code == 200, created.text

    store_dir = settings.home / "projects" / project_id / "skills" / "to-delete"
    global_dir = settings.home / "opencode" / "skills" / "to-delete"
    assert store_dir.exists()
    assert global_dir.exists()

    deleted = client.delete(
        "/api/skills",
        params={"scope": "project", "projectId": project_id, "dir": "to-delete"},
    )
    assert deleted.status_code == 200, deleted.text
    result = deleted.json()
    assert result["stillExists"] is False
    assert not store_dir.exists()
    assert not global_dir.exists()
    assert Path(result["backup"]).is_dir()
    assert (Path(result["backup"]) / "SKILL.md").exists()

    created_global = client.post(
        "/api/skills",
        json={
            "dir": "global-skill",
            "descriptionZh": "全局技能",
            "body": "全局正文",
            "scope": "global",
        },
    )
    assert created_global.status_code == 200
    removed_global = client.delete(
        "/api/skills", params={"scope": "global", "dir": "global-skill"}
    )
    assert removed_global.status_code == 200, removed_global.text
    assert not (settings.home / "opencode" / "skills" / "global-skill").exists()
    assert Path(removed_global.json()["backup"]).is_dir()
    backup_id = removed_global.json()["backupId"]
    restored = client.post(f"/api/history/{backup_id}/rollback")
    assert restored.status_code == 200, restored.text
    restored_skill = settings.home / "opencode" / "skills" / "global-skill" / "SKILL.md"
    assert restored_skill.is_file()


def test_edit_skill_global_and_project(tmp_path: Path):
    app, settings, _ = _app(tmp_path)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})
    project_id = settings.active_project_id
    created = client.post(
        "/api/skills",
        json={
            "dir": "editable",
            "descriptionZh": "初始描述",
            "body": "初始正文",
            "scope": "project",
            "projectId": project_id,
        },
    )
    assert created.status_code == 200, created.text

    detail = client.get(
        "/api/skills/detail",
        params={"scope": "project", "projectId": project_id, "dir": "editable"},
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["body"] == "初始正文"

    updated = client.put(
        "/api/skills",
        json={
            "scope": "project",
            "projectId": project_id,
            "dir": "editable",
            "name": "Editable",
            "descriptionZh": "修改后的描述",
            "body": "修改后的正文",
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["skill"]["descriptionZh"] == "修改后的描述"
    store_file = (
        settings.home / "projects" / project_id / "skills" / "editable" / "SKILL.md"
    )
    assert "修改后的正文" in store_file.read_text(encoding="utf-8")
    global_file = settings.home / "opencode" / "skills" / "editable" / "SKILL.md"
    assert "修改后的正文" in global_file.read_text(encoding="utf-8")
    assert updated.json()["backupId"]

    global_created = client.post(
        "/api/skills",
        json={
            "dir": "global-edit",
            "descriptionZh": "全局初始",
            "body": "全局初始正文",
            "scope": "global",
        },
    )
    assert global_created.status_code == 200
    global_updated = client.put(
        "/api/skills",
        json={
            "scope": "global",
            "dir": "global-edit",
            "descriptionZh": "全局修改后",
            "body": "全局修改后正文",
        },
    )
    assert global_updated.status_code == 200, global_updated.text
    assert "全局修改后正文" in (
        settings.home / "opencode" / "skills" / "global-edit" / "SKILL.md"
    ).read_text(encoding="utf-8")


def test_skill_detail_flags_corrupted_and_repairs_from_project_source(tmp_path: Path):
    app, settings, _ = _app(tmp_path)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})
    project_id = settings.active_project_id
    source = tmp_path / "bw-web" / "skills" / "broken-skill" / "SKILL.md"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(
        "---\nname: Broken Skill\ndescription: Source is healthy.\n"
        "description_zh: 源文件正常\n---\n\n正确的正文内容。\n",
        encoding="utf-8",
    )

    # The first request imports the clean source into AgentBoard's project copy.
    assert client.get("/api/skills").status_code == 200
    target = (
        settings.home / "projects" / project_id / "skills" / "broken-skill" / "SKILL.md"
    )
    assert target.is_file()

    # Simulate the running client reading a broken / stale file stream.
    target.write_text(
        "---\nname: Broken Skill\ndescription: broken\n---\n\n" + "\ufffd" * 80,
        encoding="utf-8",
    )

    detail = client.get(
        "/api/skills/detail",
        params={"scope": "project", "projectId": project_id, "dir": "broken-skill"},
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["corrupted"] is True

    rejected = client.put(
        "/api/skills",
        json={
            "scope": "project",
            "projectId": project_id,
            "dir": "broken-skill",
            "descriptionZh": "乱码",
            "body": "\ufffd" * 80,
        },
    )
    assert rejected.status_code == 400
    assert "乱码" in rejected.json()["detail"]

    repaired = client.post(
        "/api/skills/repair",
        json={"scope": "project", "projectId": project_id, "dir": "broken-skill"},
    )
    assert repaired.status_code == 200, repaired.text
    assert repaired.json()["repairedFrom"] == "project"
    assert repaired.json()["skill"]["corrupted"] is False

    after = client.get(
        "/api/skills/detail",
        params={"scope": "project", "projectId": project_id, "dir": "broken-skill"},
    )
    assert after.status_code == 200, after.text
    assert after.json()["corrupted"] is False
    assert after.json()["descriptionZh"] == "源文件正常"
    assert "正确的正文内容。" in after.json()["body"]


def test_repair_all_skills_rewrites_every_corrupted_file(tmp_path: Path):
    app, settings, _ = _app(tmp_path)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})
    project_id = settings.active_project_id
    for name in ("broken-a", "broken-b"):
        source = tmp_path / "bw-web" / "skills" / name / "SKILL.md"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(
            f"---\nname: {name}\ndescription: healthy\n---\n\n{name} 的正常正文。\n",
            encoding="utf-8",
        )
    assert client.get("/api/skills").status_code == 200

    for name in ("broken-a", "broken-b"):
        target = (
            settings.home / "projects" / project_id / "skills" / name / "SKILL.md"
        )
        target.write_text(
            "---\nname: broken\n---\n\n" + "\ufffd" * 80, encoding="utf-8"
        )

    repaired = client.post(
        "/api/skills/repair-all",
        json={"scope": "project", "projectId": project_id},
    )
    assert repaired.status_code == 200, repaired.text
    payload = repaired.json()
    assert payload["ok"] is True
    assert payload["checked"] >= 2
    assert {item["dir"] for item in payload["repaired"]} == {"broken-a", "broken-b"}
    assert payload["failed"] == []

    for name in ("broken-a", "broken-b"):
        detail = client.get(
            "/api/skills/detail",
            params={"scope": "project", "projectId": project_id, "dir": name},
        )
        assert detail.status_code == 200, detail.text
        assert detail.json()["corrupted"] is False
        assert f"{name} 的正常正文。" in detail.json()["body"]


def test_generate_skill_markdown_uses_opencode_run(tmp_path: Path, monkeypatch):
    app, settings, _ = _app(tmp_path)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})
    output = "\n".join(
        [
            json.dumps({"type": "step_start", "part": {}}),
            json.dumps(
                {
                    "type": "text",
                    "part": {"text": "## When to use\n\n生成测试\n\n## Steps\n\n1. 执行"},
                }
            ),
        ]
    )

    def fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(args=[], returncode=0, stdout=output, stderr="")

    monkeypatch.setattr("agentboard.services.opencode.run_cli", fake_run)
    response = client.post(
        "/api/skills/generate",
        json={
            "name": "demo",
            "descriptionZh": "用于测试生成",
            "body": "",
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["markdown"].startswith("## When to use")
    assert "1. 执行" in response.json()["markdown"]

    missing = client.post("/api/skills/generate", json={"body": ""})
    assert missing.status_code == 400


def test_skill_generation_job_exposes_live_log(tmp_path: Path, monkeypatch):
    app, settings, _ = _app(tmp_path)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})
    output = '{"type":"text","part":{"text":"## Steps\\n\\n1. 执行"}}\n'

    def fake_run(args, **kwargs):
        on_line = kwargs.get("on_line")
        if on_line:
            on_line("stdout", output)
        return subprocess.CompletedProcess(args=[], returncode=0, stdout=output, stderr="")

    monkeypatch.setattr("agentboard.services.opencode.run_cli", fake_run)
    started = client.post(
        "/api/skills/generate/jobs",
        json={"name": "流式 Skill", "descriptionZh": "流式测试", "body": ""},
    )
    assert started.status_code == 200, started.text
    job_id = started.json()["id"]

    data = started.json()
    for _ in range(100):
        data = client.get(f"/api/skills/generate/jobs/{job_id}").json()
        if data["status"] != "running":
            break
        time.sleep(0.05)

    assert data["status"] == "done"
    assert "## Steps" in data["markdown"]
    assert "## Steps" in data["stdout"]
    assert data["prompt"]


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