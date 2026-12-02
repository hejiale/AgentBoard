import sqlite3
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


def _case(client: TestClient, settings: Settings) -> str:
    response = client.post(
        "/api/test-cases",
        json={
            "projectId": settings.active_project_id,
            "name": "创建应用",
            "url": "http://127.0.0.1:3010/apps",
            "description": "打开应用列表并创建应用，检查接口报错。",
            "steps": "goto /apps\nclick text=添加\nassert text=创建应用成功",
            "username": "admin",
            "password": "secret",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["case"]["id"]


def _run(app, settings: Settings, case_id: str) -> str:
    store = app.state.test_cases
    run = store.create_run(case_id, settings.active_project_id)
    run_id = run["id"]
    store.add_run_step(
        run_id,
        step_index=1,
        action="goto",
        raw="goto /apps",
        status="passed",
        duration_ms=120,
    )
    store.add_run_step(
        run_id,
        step_index=2,
        action="assert",
        raw="assert text=创建应用成功",
        status="failed",
        duration_ms=5007,
        error="Locator.wait_for: Timeout 5000ms exceeded.",
    )
    for _ in range(3):
        store.add_run_event(
            run_id,
            {
                "kind": "console",
                "level": "warning",
                "text": "React Router Future Flag Warning: v7_startTransition",
                "url": "http://127.0.0.1:3010/assets/app.js",
                "at": "2026-12-01T09:31:41.000",
            },
        )
    store.add_run_event(
        run_id,
        {
            "kind": "console",
            "level": "log",
            "text": 'signStr /baseUser/current {"token":"eyJhbGciOiJSUzI1NiJ9.payload.signature"}',
            "url": "http://127.0.0.1:3010/app.js",
            "at": "2026-12-01T09:31:42.000",
        },
    )
    store.add_run_event(
        run_id,
        {
            "kind": "console",
            "level": "error",
            "text": "Authorization: Bearer eyJhbGciOiJSUzI1NiJ9.cGF5bG9hZGRhdGE.c2lnbmF0dXJlZGF0YQ",
            "url": "http://127.0.0.1:3010/app.js",
            "at": "2026-12-01T09:31:42.500",
        },
    )
    store.add_run_event(
        run_id,
        {
            "kind": "pageerror",
            "level": "error",
            "text": "TypeError: Cannot read properties of undefined (reading 'name')\n"
            "    at createApp (app.js:42:7)",
            "at": "2026-12-01T09:31:43.000",
        },
    )
    store.add_run_event(
        run_id,
        {
            "kind": "http",
            "level": "error",
            "text": "500 POST http://127.0.0.1:3010/api/apps",
            "status": 500,
            "url": "http://127.0.0.1:3010/api/apps",
            "at": "2026-12-01T09:31:44.000",
        },
    )
    store.finish_run(
        run_id,
        status="failed",
        duration_ms=6000,
        error="第 2 步失败：Locator.wait_for: Timeout 5000ms exceeded.",
        login_ok=True,
        login_message="已自动登录",
        page_url="http://127.0.0.1:3010/apps",
        page_title="我的应用",
        http_status=200,
    )
    return run_id


def test_knowledge_sync_search_and_redaction(tmp_path: Path):
    app, settings, client = _app(tmp_path)
    case_id = _case(client, settings)
    run_id = _run(app, settings, case_id)

    synced = client.post("/api/kb/sync", json={"projectId": settings.active_project_id})
    assert synced.status_code == 200, synced.text
    payload = synced.json()
    assert payload["indexed"] >= 1
    assert payload["skipped"] >= 1
    assert payload["stats"]["documents"] >= 2
    assert payload["stats"]["chunks"] > 0
    assert payload["stats"]["tokenizer"] in {"trigram", "unicode61"}

    search = client.get(
        "/api/kb/search",
        params={"q": "创建应用成功", "projectId": settings.active_project_id},
    )
    assert search.status_code == 200, search.text
    hits = search.json()["hits"]
    assert hits
    assert any(hit["runId"] == run_id for hit in hits)
    assert any(hit["citation"].startswith(f"run:{run_id}") for hit in hits)

    document = client.get(f"/api/kb/documents/run:{run_id}")
    assert document.status_code == 200, document.text
    content = document.json()["document"]["content"]
    assert "eyJhbGciOiJSUzI1NiJ9" not in content
    assert "<jwt>" in content
    assert "React Router Future Flag Warning" in content

    errors = client.get(
        "/api/kb/errors", params={"projectId": settings.active_project_id}
    ).json()["errors"]
    assert errors
    step_error = next(item for item in errors if item["kind"] == "step")
    assert step_error["selector"] == "创建应用成功"

    warning = next(
        item
        for item in errors
        if item["kind"] == "console" and item["level"] == "warning"
    )
    assert warning["occurrences"] == 3

    updated = client.put(
        f"/api/kb/errors/{step_error['id']}",
        json={
            "status": "fixed",
            "rootCause": "提交后被接口 500 打断",
            "fix": "修复 createApp 的空值判断",
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["error"]["status"] == "fixed"

    note = client.post(
        "/api/kb/annotations",
        json={
            "runId": run_id,
            "kind": "root_cause",
            "content": "createApp 在读取 name 前没有判空。",
        },
    )
    assert note.status_code == 200, note.text
    assert note.json()["annotation"]["kind"] == "root_cause"

    note_hits = client.get(
        "/api/kb/search",
        params={"q": "判空", "projectId": settings.active_project_id},
    ).json()["hits"]
    assert any(hit["sourceType"] == "annotation" for hit in note_hits)

    rebuilt = client.post("/api/kb/sync", json={"full": True})
    assert rebuilt.status_code == 200, rebuilt.text
    notes = client.get("/api/kb/annotations", params={"runId": run_id}).json()
    assert notes["count"] == 1
    note_hits = client.get(
        "/api/kb/search",
        params={"q": "判空", "projectId": settings.active_project_id},
    ).json()["hits"]
    assert any(hit["sourceType"] == "annotation" for hit in note_hits)
    errors_after = client.get(
        "/api/kb/errors", params={"projectId": settings.active_project_id}
    ).json()["errors"]
    step_after = next(item for item in errors_after if item["kind"] == "step")
    assert step_after["status"] == "fixed"
    assert step_after["rootCause"] == "提交后被接口 500 打断"


def test_knowledge_sync_is_idempotent(tmp_path: Path):
    app, settings, client = _app(tmp_path)
    case_id = _case(client, settings)
    _run(app, settings, case_id)

    first = client.post("/api/kb/sync", json={}).json()
    second = client.post("/api/kb/sync", json={}).json()
    assert second["stats"]["documents"] == first["stats"]["documents"]
    assert second["stats"]["chunks"] == first["stats"]["chunks"]

    errors = client.get(
        "/api/kb/errors", params={"projectId": settings.active_project_id}
    ).json()["errors"]
    warning = next(
        item
        for item in errors
        if item["kind"] == "console" and item["level"] == "warning"
    )
    assert warning["occurrences"] == 3

    rebuilt = client.post("/api/kb/sync", json={"full": True}).json()
    assert rebuilt["indexed"] >= 2
    assert rebuilt["stats"]["documents"] == first["stats"]["documents"]
    errors = client.get(
        "/api/kb/errors", params={"projectId": settings.active_project_id}
    ).json()["errors"]
    warning = next(
        item
        for item in errors
        if item["kind"] == "console" and item["level"] == "warning"
    )
    assert warning["occurrences"] == 3


def test_annotation_accepts_run_citation_and_document_chunk_count(tmp_path: Path):
    app, settings, client = _app(tmp_path)
    case_id = _case(client, settings)
    run_id = _run(app, settings, case_id)
    synced = client.post("/api/kb/sync", json={"projectId": settings.active_project_id})
    assert synced.status_code == 200, synced.text

    note = client.post(
        "/api/kb/annotations",
        json={
            "runId": f"run:{run_id}#step-1",
            "kind": "root_cause",
            "content": "引用格式也应当被接受。",
        },
    )
    assert note.status_code == 200, note.text
    assert note.json()["annotation"]["runId"] == run_id
    notes = client.get("/api/kb/annotations", params={"runId": run_id}).json()
    assert notes["count"] == 1

    document = client.get(f"/api/kb/documents/run:{run_id}").json()["document"]
    assert document["chunkCount"] == len(document["chunks"])
    assert document["chunkCount"] > 0


def test_knowledge_auto_verifies_and_reopens_signatures(tmp_path: Path):
    app, settings, client = _app(tmp_path)
    case_id = _case(client, settings)
    knowledge = app.state.knowledge
    store = app.state.test_cases

    failed_id = _run(app, settings, case_id)
    connection = sqlite3.connect(settings.db_path)
    connection.execute(
        "UPDATE test_runs SET started_at = '2020-01-01T00:00:00' WHERE id = ?",
        (failed_id,),
    )
    connection.commit()
    connection.close()
    knowledge.index_run(failed_id)
    open_errors = client.get(
        "/api/kb/errors", params={"projectId": settings.active_project_id}
    ).json()["errors"]
    assert any(item["status"] == "open" for item in open_errors)

    passed = store.create_run(case_id, settings.active_project_id)
    passed_id = passed["id"]
    store.add_run_step(
        passed_id,
        step_index=1,
        action="goto",
        raw="goto /apps",
        status="passed",
        duration_ms=100,
    )
    store.finish_run(passed_id, status="passed", duration_ms=100)
    knowledge.index_run(passed_id)
    assert knowledge.auto_verify_case(case_id, passed_id) >= 1

    fixed = client.get(
        "/api/kb/errors", params={"projectId": settings.active_project_id}
    ).json()["errors"]
    verified = [item for item in fixed if item["status"] == "fixed"]
    assert verified
    assert any(item["verifiedRunId"] == passed_id for item in verified)

    # A newer failure with the same signature reopens the fixed error.
    failed_again = store.create_run(case_id, settings.active_project_id)
    again_id = failed_again["id"]
    store.add_run_step(
        again_id,
        step_index=1,
        action="assert",
        raw="assert text=创建应用成功",
        status="failed",
        duration_ms=5000,
        error="Locator.wait_for: Timeout 5000ms exceeded.",
    )
    store.finish_run(
        again_id,
        status="failed",
        duration_ms=5000,
        error="第 1 步失败：Locator.wait_for: Timeout 5000ms exceeded.",
    )
    connection = sqlite3.connect(settings.db_path)
    connection.execute(
        "UPDATE test_runs SET started_at = '2030-01-01T00:00:00' WHERE id = ?",
        (again_id,),
    )
    connection.commit()
    connection.close()
    knowledge.index_run(again_id)
    reopened = client.get(
        "/api/kb/errors", params={"projectId": settings.active_project_id}
    ).json()["errors"]
    assert any(
        item["status"] == "open" and item["verifiedRunId"] is None
        for item in reopened
    )


def test_knowledge_short_query_uses_like(tmp_path: Path):
    app, settings, client = _app(tmp_path)
    case_id = _case(client, settings)
    _run(app, settings, case_id)
    client.post("/api/kb/sync", json={})

    response = client.get("/api/kb/search", params={"q": "应用"})
    assert response.status_code == 200
    assert response.json()["mode"] == "like"
    assert response.json()["hits"]