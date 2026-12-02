import sqlite3
import time
from pathlib import Path

from fastapi.testclient import TestClient

from agentboard.app import create_app
from agentboard.config import Settings


def _app(tmp_path: Path):
    project = tmp_path / "demo-project"
    project.mkdir()
    settings = Settings(home=tmp_path / "home")
    settings.add_project(str(project), "demo")
    app = create_app(settings)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})
    return app, settings, client


def _payload(settings: Settings, **overrides):
    payload = {
        "projectId": settings.active_project_id,
        "name": "订单列表检查",
        "url": "http://127.0.0.1:3010/orders",
        "description": "进入订单列表并检查接口",
        "steps": "wait 800\nclick text=订单管理\nassert no-api-error",
        "username": "admin",
        "password": "secret",
        "tags": "smoke, 订单",
    }
    payload.update(overrides)
    return payload


def test_test_case_crud_hides_password(tmp_path: Path):
    app, settings, client = _app(tmp_path)

    created = client.post("/api/test-cases", json=_payload(settings))
    assert created.status_code == 200, created.text
    case = created.json()["case"]
    assert case["name"] == "订单列表检查"
    assert case["hasPassword"] is True
    assert case["stepCount"] == 3
    assert case["tags"] == "smoke, 订单"
    assert "password" not in case
    assert "password_secret" not in case

    listed = client.get("/api/test-cases", params={"projectId": settings.active_project_id})
    assert listed.status_code == 200
    assert listed.json()["count"] == 1
    assert "password" not in listed.json()["cases"][0]

    detail = client.get(f"/api/test-cases/{case['id']}")
    assert detail.status_code == 200
    assert detail.json()["case"]["steps"].startswith("wait 800")
    assert "password" not in detail.json()["case"]

    # Blank password on update keeps the stored secret.
    updated = client.put(
        f"/api/test-cases/{case['id']}",
        json=_payload(settings, name="订单列表检查 v2", password=""),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["case"]["name"] == "订单列表检查 v2"
    assert updated.json()["case"]["hasPassword"] is True

    connection = sqlite3.connect(settings.db_path)
    try:
        stored = connection.execute(
            "SELECT password_secret FROM test_cases WHERE id = ?", (case["id"],)
        ).fetchone()[0]
    finally:
        connection.close()
    assert stored
    assert "secret" not in stored

    deleted = client.delete(f"/api/test-cases/{case['id']}")
    assert deleted.status_code == 200
    assert client.get("/api/test-cases").json()["count"] == 0


def test_test_case_rejects_unknown_project(tmp_path: Path):
    _, settings, client = _app(tmp_path)
    response = client.post(
        "/api/test-cases",
        json=_payload(settings, projectId="missing"),
    )
    assert response.status_code == 400
    assert "项目" in response.json()["detail"]


def test_test_case_returns_step_warnings(tmp_path: Path):
    _, settings, client = _app(tmp_path)
    response = client.post(
        "/api/test-cases",
        json=_payload(settings, steps="open http://localhost:3010\nwait 1000"),
    )
    assert response.status_code == 200
    assert response.json()["warnings"]
    assert "open" in response.json()["warnings"][0]


def test_test_run_audit_and_routes(tmp_path: Path):
    app, settings, client = _app(tmp_path)
    created = client.post("/api/test-cases", json=_payload(settings))
    case_id = created.json()["case"]["id"]
    store = app.state.test_cases

    run = store.create_run(case_id, settings.active_project_id)
    run_id = run["id"]
    store.add_run_step(
        run_id,
        step_index=1,
        action="wait",
        raw="wait 800",
        status="passed",
        duration_ms=800,
    )
    store.add_run_event(
        run_id,
        {
            "kind": "http",
            "level": "error",
            "text": "500 GET /api/orders",
            "resource": "fetch",
            "status": 500,
            "at": "2026-11-30T20:00:00.000",
        },
    )
    artifact_dir = settings.tests_dir / run_id
    artifact_dir.mkdir(parents=True)
    (artifact_dir / "step-01.png").write_bytes(b"png")
    store.add_run_artifact(
        run_id,
        kind="screenshot",
        path=str(artifact_dir / "step-01.png"),
        bytes_size=3,
        sha256="hash",
    )
    store.finish_run(
        run_id,
        status="failed",
        duration_ms=1200,
        error="第 2 步失败：500",
        login_ok=True,
        login_message="已自动登录",
        page_url="http://127.0.0.1:3010/orders",
        page_title="订单",
        http_status=200,
    )

    detail = client.get(f"/api/test-cases/runs/{run_id}")
    assert detail.status_code == 200, detail.text
    payload = detail.json()
    assert payload["status"] == "failed"
    assert payload["login"]["ok"] is True
    assert payload["steps"][0]["raw"] == "wait 800"
    assert payload["events"][0]["status"] == 500
    assert payload["artifacts"][0]["url"].endswith("/artifacts/step-01.png")
    assert payload["page"]["url"].endswith("/orders")

    runs = client.get(f"/api/test-cases/{case_id}/runs")
    assert runs.status_code == 200
    assert runs.json()["count"] == 1

    anonymous = TestClient(app)
    image = anonymous.get(f"/api/test-cases/runs/{run_id}/artifacts/step-01.png")
    assert image.status_code == 200
    assert image.content == b"png"


def test_stop_run_endpoint_passes_run_id(tmp_path: Path):
    app, _, client = _app(tmp_path)

    class FakeRunner:
        def __init__(self) -> None:
            self.calls: list[str | None] = []

        async def stop(self, run_id: str | None = None):
            self.calls.append(run_id)
            return {"id": run_id, "status": "cancelled"}

    fake = FakeRunner()
    app.state.test_case_runner = fake
    response = client.post("/api/test-cases/runs/run-demo/stop")

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "cancelled"
    assert fake.calls == ["run-demo"]


def test_ai_refine_timeout_error_does_not_leak_prompt(tmp_path: Path, monkeypatch):
    app, _, _ = _app(tmp_path)
    opencode = app.state.opencode

    def fail(*_args, **_kwargs):
        raise RuntimeError("opencode 执行超时（180s）")

    monkeypatch.setattr("agentboard.services.opencode.run_cli", fail)
    try:
        opencode.generate_test_case_steps(
            {
                "name": "订单检查",
                "url": "http://127.0.0.1:3010/orders",
                "description": "进入订单页面并检查接口",
                "steps": "",
            }
        )
    except ValueError as exc:
        message = str(exc)
    else:
        raise AssertionError("expected refine timeout")
    assert "超时" in message
    assert "测试用例步骤生成器" not in message
    assert "只允许这些动作" not in message


def test_ai_refine_job_returns_steps(tmp_path: Path, monkeypatch):
    app, settings, client = _app(tmp_path)
    opencode = app.state.opencode

    def fake_generate(payload, *, on_start=None, on_line=None):
        assert "订单" in payload["description"]
        assert "password" not in str(payload)
        if on_start:
            on_start("opencode run", settings.home, "prompt")
        if on_line:
            on_line("stdout", "ok\n")
        return {
            "ok": True,
            "markdown": "wait 800\nclick text=订单管理\nassert no-api-error",
            "warnings": ["第 9 行：示例警告"],
            "log": {
                "command": "opencode run",
                "cwd": str(settings.home),
                "prompt": "prompt",
                "stdout": "ok\n",
                "stderr": "",
                "exitCode": 0,
                "durationMs": 1,
            },
        }

    monkeypatch.setattr(opencode, "generate_test_case_steps", fake_generate)

    started = client.post(
        "/api/test-cases/refine/jobs",
        json={
            "projectId": settings.active_project_id,
            "name": "订单检查",
            "url": "http://127.0.0.1:3010/orders",
            "description": "进入订单页面并检查接口",
            "steps": "",
        },
    )
    assert started.status_code == 200, started.text
    job_id = started.json()["id"]

    job = None
    for _ in range(20):
        response = client.get(f"/api/test-cases/refine/jobs/{job_id}")
        assert response.status_code == 200
        job = response.json()
        if job["status"] != "running":
            break
        time.sleep(0.05)

    assert job is not None
    assert job["status"] == "done", job
    assert job["markdown"].startswith("wait 800")
    assert job["warnings"] == ["第 9 行：示例警告"]