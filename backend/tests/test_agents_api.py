import io
import json
from pathlib import Path
import subprocess
import time
import zipfile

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
                {"action": "edit", "resource": "apps/*/src/**", "effect": "allow"},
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


def test_preview_warns_for_broad_shell_and_edit(tmp_path: Path):
    app, settings, _ = _app(tmp_path)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})

    response = client.post(
        "/api/agents/preview",
        json={
            "id": "risky",
            "scope": "global",
            "description": "risky agent",
            "permissions": [
                {"action": "shell", "resource": "*", "effect": "allow"},
                {"action": "edit", "resource": "*", "effect": "allow"},
            ],
            "body": "你是测试 Agent，正文长度需要超过二十个字符。",
        },
    )

    assert response.status_code == 200
    warnings = response.json()["warnings"]
    assert any("shell" in item for item in warnings)
    assert any("edit/write" in item for item in warnings)
    errors = response.json()["errors"]
    assert any("shell" in item for item in errors)
    assert any("edit" in item for item in errors)


def test_save_agent_blocks_broad_permissions(tmp_path: Path):
    app, settings, _ = _app(tmp_path)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})

    response = client.post(
        "/api/agents",
        json={
            "id": "risky",
            "scope": "global",
            "description": "risky agent",
            "permissions": [
                {"action": "shell", "resource": "*", "effect": "allow"},
            ],
            "body": "你是测试 Agent，正文长度需要超过二十个字符。",
        },
    )

    assert response.status_code != 200
    assert "高风险权限" in response.text
    assert not (settings.home / "opencode" / "agents" / "risky.md").exists()


def test_agent_profile_sidecar_and_route_preview(tmp_path: Path, monkeypatch):
    app, settings, opencode = _app(tmp_path)
    monkeypatch.setattr(opencode, "reload", lambda *args, **kwargs: {"ok": True, "output": "stub"})
    monkeypatch.setattr(opencode, "_agent_visible", lambda *args: True)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})

    response = client.post(
        "/api/agents",
        json={
            "id": "bw-ui",
            "scope": "project",
            "description": "UI 页面实现",
            "mode": "all",
            "permissions": [{"action": "edit", "resource": "apps/*/src/pages/**", "effect": "allow"}],
            "profile": {
                "capabilities": ["ui"],
                "triggers": ["UI\\s*图|设计稿"],
                "allowPaths": ["apps/*/src/pages/**"],
                "denyPaths": ["apps/*/src/api/**"],
                "owner": "tester",
                "version": "1.0.0",
            },
            "body": "你是 UI 实现 Agent，按 UI 图和需求文档还原页面。",
        },
    )

    assert response.status_code == 200, response.text
    target = (
        settings.home
        / "projects"
        / settings.active_project_id
        / "agents"
        / "bw-ui.md"
    )
    sidecar = target.with_name("bw-ui.agentboard.json")
    assert sidecar.exists()
    assert json.loads(sidecar.read_text(encoding="utf-8"))["capabilities"] == ["ui"]

    route_file = settings.home / "agent-routes.json"
    routes = json.loads(route_file.read_text(encoding="utf-8"))
    assert any(item["agent"] == "bw-ui" for item in routes)

    preview = client.post(
        "/api/agents/route-preview",
        json={"text": "按 UI 图实现页面"},
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["matched"]["agent"] == "bw-ui"

    deleted = client.delete("/api/agents/bw-ui?scope=project")
    assert deleted.status_code == 200, deleted.text
    assert not sidecar.exists()
    routes = json.loads(route_file.read_text(encoding="utf-8"))
    assert all(item["agent"] != "bw-ui" for item in routes)


def test_recent_agent_routes_and_export(tmp_path: Path):
    app, settings, _ = _app(tmp_path)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})

    logs = settings.home / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "agent-routes.jsonl").write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "at": "2026-12-03T10:00:00",
                        "text": "按 UI 图实现页面",
                        "agent": "bw-ui",
                        "reason": "matched",
                        "image": True,
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "at": "2026-12-03T10:01:00",
                        "text": "接口报错 500",
                        "agent": "api-doctor",
                        "reason": "matched",
                        "image": False,
                    },
                    ensure_ascii=False,
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    recent = client.get("/api/agents/routes/recent?limit=10")
    assert recent.status_code == 200, recent.text
    assert recent.json()["routes"][0]["agent"] == "api-doctor"
    assert recent.json()["count"] == 2

    exported = client.get("/api/export")
    assert exported.status_code == 200, exported.text
    assert exported.headers["content-type"].startswith("application/zip")
    with zipfile.ZipFile(io.BytesIO(exported.content)) as archive:
        names = set(archive.namelist())
    assert "backup.json" in names
    assert "data/config.json" in names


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
        "permissions": [{"action": "edit", "resource": "apps/*/src/**", "effect": "allow"}],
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


def test_generate_agent_markdown_uses_description_and_skills(tmp_path: Path, monkeypatch):
    app, settings, _ = _app(tmp_path)
    _write_skill(settings.home / "opencode" / "skills", "bw-i18n", "i18n helper")
    client = TestClient(app, headers={"x-agentboard-token": settings.token})
    captured: dict[str, list[str]] = {}
    output = "\n".join(
        [
            json.dumps({"type": "step_start", "part": {}}),
            json.dumps(
                {
                    "type": "text",
                    "part": {"text": "你是测试 Agent。\n\n先检查 i18n。"},
                }
            ),
        ]
    )

    def fake_run(args, **kwargs):
        captured["args"] = args
        return subprocess.CompletedProcess(args=[], returncode=0, stdout=output, stderr="")

    monkeypatch.setattr("agentboard.services.opencode.run_cli", fake_run)
    response = client.post(
        "/api/agents/generate",
        json={
            "id": "demo",
            "description": "负责检查国际化",
            "scope": "global",
            "mode": "primary",
            "skills": [{"scope": "global", "projectId": None, "dir": "bw-i18n"}],
            "body": "",
        },
    )

    assert response.status_code == 200, response.text
    assert response.json()["markdown"].startswith("你是测试 Agent")
    assert response.json()["log"]["exitCode"] == 0
    prompt = captured["args"][-1]
    assert "负责检查国际化" in prompt
    assert "bw-i18n" in prompt
    assert "i18n helper" in prompt

    missing = client.post(
        "/api/agents/generate",
        json={"description": "   ", "scope": "global", "skills": [], "body": ""},
    )
    assert missing.status_code == 400
    assert "描述" in missing.json()["detail"]


def test_generate_agent_markdown_uses_configured_model(tmp_path: Path, monkeypatch):
    app, settings, _ = _app(tmp_path)
    settings.update({"generationModel": "alibaba-token-plan-cn/qwen3.8-max"})
    client = TestClient(app, headers={"x-agentboard-token": settings.token})
    captured: dict[str, list[str]] = {}
    output = json.dumps({"type": "text", "part": {"text": "生成的正文"}})

    def fake_run(args, **kwargs):
        captured["args"] = args
        return subprocess.CompletedProcess(args=[], returncode=0, stdout=output, stderr="")

    monkeypatch.setattr("agentboard.services.opencode.run_cli", fake_run)
    response = client.post(
        "/api/agents/generate",
        json={"id": "demo", "description": "负责生成", "scope": "global", "body": ""},
    )

    assert response.status_code == 200, response.text
    args = captured["args"]
    assert args[:5] == ["run", "--format", "json", "--agent", "plan"]
    assert args[5:7] == ["--model", "alibaba-token-plan-cn/qwen3.8-max"]
    assert response.json()["log"]["command"] == (
        "opencode run --format json --agent plan "
        "--model alibaba-token-plan-cn/qwen3.8-max"
    )


def test_generate_agent_markdown_explains_context_limit(tmp_path: Path, monkeypatch):
    app, settings, _ = _app(tmp_path)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})
    error_event = json.dumps(
        {
            "type": "error",
            "error": {
                "type": "provider.invalid-request",
                "message": (
                    "Upstream request failed: [400] Requested token count exceeds "
                    "the model's maximum context length of 262144 tokens."
                ),
            },
        }
    )

    def fake_run(args, **kwargs):
        return subprocess.CompletedProcess(
            args=[], returncode=1, stdout=error_event, stderr=""
        )

    monkeypatch.setattr("agentboard.services.opencode.run_cli", fake_run)
    response = client.post(
        "/api/agents/generate",
        json={"id": "demo", "description": "负责生成", "scope": "global", "body": ""},
    )

    assert response.status_code == 400
    detail = response.json()["detail"]
    assert "上下文长度不足" in detail
    assert "AI 生成模型" in detail
    assert "maximum context length" in detail


def test_edit_agent_can_move_project_to_global(tmp_path: Path, monkeypatch):
    app, settings, opencode = _app(tmp_path)
    monkeypatch.setattr(opencode, "reload", lambda *args, **kwargs: {"ok": True, "output": "stub"})
    monkeypatch.setattr(opencode, "_agent_visible", lambda *args: True)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})
    project_id = settings.active_project_id

    created = client.post(
        "/api/agents",
        json={
            "id": "move-me",
            "scope": "project",
            "projectId": project_id,
            "description": "move test",
            "mode": "primary",
            "body": "项目版本",
        },
    )
    assert created.status_code == 200, created.text
    old_target = settings.home / "projects" / project_id / "agents" / "move-me.md"
    assert old_target.exists()

    moved = client.post(
        "/api/agents",
        json={
            "id": "move-me",
            "scope": "global",
            "projectId": None,
            "originalScope": "project",
            "originalProjectId": project_id,
            "description": "move test",
            "mode": "primary",
            "body": "全局版本",
        },
    )
    assert moved.status_code == 200, moved.text
    assert not old_target.exists()
    assert moved.json()["agent"]["scope"] == "global"
    assert "全局版本" in (
        settings.home / "opencode" / "agents" / "move-me.md"
    ).read_text(encoding="utf-8")


def test_edit_agent_can_move_global_to_inactive_project(tmp_path: Path, monkeypatch):
    app, settings, opencode = _app(tmp_path)
    monkeypatch.setattr(opencode, "reload", lambda *args, **kwargs: {"ok": True, "output": "stub"})
    monkeypatch.setattr(opencode, "_agent_visible", lambda *args: True)
    other = tmp_path / "other-project"
    other.mkdir()
    other_project = settings.add_project(str(other))
    client = TestClient(app, headers={"x-agentboard-token": settings.token})

    created = client.post(
        "/api/agents",
        json={
            "id": "move-me",
            "scope": "global",
            "description": "move test",
            "mode": "primary",
            "body": "全局版本",
        },
    )
    assert created.status_code == 200, created.text
    old_target = settings.home / "opencode" / "agents" / "move-me.md"
    assert old_target.exists()

    moved = client.post(
        "/api/agents",
        json={
            "id": "move-me",
            "scope": "project",
            "projectId": other_project["id"],
            "originalScope": "global",
            "originalProjectId": None,
            "description": "move test",
            "mode": "primary",
            "body": "其他项目版本",
        },
    )
    assert moved.status_code == 200, moved.text
    assert not old_target.exists()
    assert moved.json()["agent"]["scope"] == "project"
    assert moved.json()["agent"]["projectId"] == other_project["id"]
    assert (
        settings.home
        / "projects"
        / other_project["id"]
        / "agents"
        / "move-me.md"
    ).exists()


def test_agent_generation_job_exposes_live_log(tmp_path: Path, monkeypatch):
    app, settings, _ = _app(tmp_path)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})
    output = '{"type":"text","part":{"text":"流式输出"}}\n'

    def fake_run(args, **kwargs):
        on_line = kwargs.get("on_line")
        if on_line:
            on_line("stdout", output)
        return subprocess.CompletedProcess(args=[], returncode=0, stdout=output, stderr="")

    monkeypatch.setattr("agentboard.services.opencode.run_cli", fake_run)
    started = client.post(
        "/api/agents/generate/jobs",
        json={
            "description": "流式测试",
            "scope": "global",
            "mode": "primary",
            "skills": [],
            "body": "",
        },
    )
    assert started.status_code == 200, started.text
    job_id = started.json()["id"]

    data = started.json()
    for _ in range(100):
        data = client.get(f"/api/agents/generate/jobs/{job_id}").json()
        if data["status"] != "running":
            break
        time.sleep(0.05)

    assert data["status"] == "done"
    assert data["markdown"] == "流式输出"
    assert "流式输出" in data["stdout"]
    assert data["prompt"]
    assert data["exitCode"] == 0


def test_generate_agent_failure_returns_process_log(tmp_path: Path, monkeypatch):
    app, settings, _ = _app(tmp_path)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})

    def fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(
            args=[],
            returncode=1,
            stdout='{"type":"error","error":"bad"}\n',
            stderr="model unavailable\n",
        )

    monkeypatch.setattr("agentboard.services.opencode.run_cli", fake_run)
    response = client.post(
        "/api/agents/generate",
        json={"description": "demo", "scope": "global", "skills": [], "body": ""},
    )

    assert response.status_code == 400
    body = response.json()
    assert "log" in body
    assert body["log"]["exitCode"] == 1
    assert "model unavailable" in body["log"]["stderr"]


def test_generate_agent_prompt_drops_nul_body_bytes(tmp_path: Path, monkeypatch):
    app, settings, _ = _app(tmp_path)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})
    captured: dict[str, str] = {}
    output = '{"type":"text","part":{"text":"新正文"}}\n'

    def fake_run(args, **kwargs):
        captured["prompt"] = args[-1]
        return subprocess.CompletedProcess(args=[], returncode=0, stdout=output, stderr="")

    monkeypatch.setattr("agentboard.services.opencode.run_cli", fake_run)
    response = client.post(
        "/api/agents/generate",
        json={
            "description": "调试接口",
            "scope": "global",
            "skills": [],
            "body": "旧正文\x00\x00尾",
        },
    )

    assert response.status_code == 200, response.text
    assert "\x00" not in captured["prompt"]
    assert "旧正文尾" in captured["prompt"]


def test_generate_agent_ignores_replacement_heavy_body(tmp_path: Path, monkeypatch):
    app, settings, _ = _app(tmp_path)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})
    captured: dict[str, str] = {}
    output = '{"type":"text","part":{"text":"新正文"}}\n'

    def fake_run(args, **kwargs):
        captured["prompt"] = args[-1]
        return subprocess.CompletedProcess(args=[], returncode=0, stdout=output, stderr="")

    monkeypatch.setattr("agentboard.services.opencode.run_cli", fake_run)
    response = client.post(
        "/api/agents/generate",
        json={
            "description": "调试接口",
            "scope": "global",
            "skills": [],
            "body": "\ufffd" * 60,
        },
    )

    assert response.status_code == 200, response.text
    assert "当前正文：无" in captured["prompt"]
    assert response.json()["warnings"]


def test_save_and_read_agent_strip_nul_from_body(tmp_path: Path, monkeypatch):
    app, settings, opencode = _app(tmp_path)
    monkeypatch.setattr(opencode, "reload", lambda *args, **kwargs: {"ok": True, "output": "stub"})
    monkeypatch.setattr(opencode, "_agent_visible", lambda *args: True)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})

    saved = client.post(
        "/api/agents",
        json={
            "id": "no-nul",
            "scope": "global",
            "description": "x",
            "mode": "primary",
            "body": "正文\x00不应落盘",
        },
    )
    assert saved.status_code == 200, saved.text

    target = settings.home / "opencode" / "agents" / "no-nul.md"
    raw = target.read_bytes()
    assert b"\x00" not in raw
    assert "正文不应落盘" in raw.decode("utf-8")

    detail = client.get("/api/agents/no-nul", params={"scope": "global"}).json()
    assert detail["body"] == "正文不应落盘"