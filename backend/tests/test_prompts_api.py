from pathlib import Path

from fastapi.testclient import TestClient

from agentboard.app import create_app
from agentboard.config import Settings
from agentboard.services.prompts import PromptStore, estimate_tokens, variables_of


def _app(tmp_path: Path):
    project = tmp_path / "demo-project"
    project.mkdir()
    settings = Settings(home=tmp_path / "home")
    settings.add_project(str(project), "demo")
    app = create_app(settings)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})
    return app, settings, client


def test_variables_and_estimate():
    assert variables_of("Review {{path}} with {{ user }} and {{path}}") == [
        "path",
        "user",
    ]
    assert estimate_tokens("检查 src/app.ts 的接口") > 0


def test_prompt_snippet_crud_and_versions(tmp_path: Path):
    _, settings, client = _app(tmp_path)
    project_id = settings.active_project_id

    created = client.post(
        "/api/prompts",
        json={
            "scope": "project",
            "projectId": project_id,
            "kind": "snippet",
            "title": "接口排查片段",
            "description": "排查接口时使用",
            "body": "检查 {{path}} 的响应，并引用 run:<id>#step-<n>。",
            "tags": "api,debug",
        },
    )
    assert created.status_code == 200, created.text
    entry = created.json()["prompt"]
    assert entry["kind"] == "snippet"
    assert entry["variables"] == ["path"]
    assert entry["scope"] == "project"

    listed = client.get("/api/prompts", params={"projectId": project_id})
    assert listed.status_code == 200
    assert listed.json()["count"] == 1

    updated = client.put(
        f"/api/prompts/{entry['id']}",
        json={
            "scope": "project",
            "projectId": project_id,
            "kind": "snippet",
            "title": "接口排查片段 v2",
            "description": "排查接口时使用",
            "body": "检查 {{path}} 和 {{url}}。",
            "tags": "api",
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["prompt"]["variables"] == ["path", "url"]

    versions = client.get(f"/api/prompts/{entry['id']}/versions").json()["versions"]
    assert len(versions) >= 2

    restored = client.post(
        f"/api/prompts/{entry['id']}/versions/{versions[-1]['id']}/restore"
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["prompt"]["variables"] == ["path"]

    deleted = client.delete(f"/api/prompts/{entry['id']}")
    assert deleted.status_code == 200
    assert client.get("/api/prompts").json()["count"] == 0


def test_command_requires_id_and_applies(tmp_path: Path, monkeypatch):
    app, settings, client = _app(tmp_path)
    project_id = settings.active_project_id
    calls: list[tuple] = []

    def fake_save(command_id, scope, project_id_arg, markdown):
        calls.append((command_id, scope, project_id_arg, markdown))
        return {"ok": True, "path": "stub.md"}

    monkeypatch.setattr(app.state.opencode, "save_command_file", fake_save)
    monkeypatch.setattr(
        app.state.opencode,
        "command_path",
        lambda command_id, scope, project_id_arg=None: "stub.md",
    )

    missing = client.post(
        "/api/prompts",
        json={
            "scope": "global",
            "kind": "command",
            "title": "Review",
            "body": "Review $ARGUMENTS.",
        },
    )
    assert missing.status_code == 400

    created = client.post(
        "/api/prompts",
        json={
            "scope": "global",
            "kind": "command",
            "commandId": "team/review",
            "title": "团队 Review",
            "description": "Review code",
            "body": "Review $ARGUMENTS. Report bugs first.",
            "meta": {"agent": "plan", "subagent": True},
        },
    )
    assert created.status_code == 200, created.text
    entry = created.json()["prompt"]
    assert entry["targetPath"] == "stub.md"
    assert calls and calls[0][0] == "team/review"
    assert "description:" in calls[0][3]
    assert "agent:" in calls[0][3]
    assert "subagent: true" in calls[0][3]

    duplicate = client.post(
        "/api/prompts",
        json={
            "scope": "global",
            "kind": "command",
            "commandId": "team/review",
            "title": "Duplicate",
            "body": "x",
        },
    )
    assert duplicate.status_code == 400

    # Moving scope/project is rejected for commands.
    moved = client.put(
        f"/api/prompts/{entry['id']}",
        json={
            "scope": "project",
            "projectId": project_id,
            "kind": "command",
            "commandId": "team/review",
            "title": "团队 Review",
            "body": "Review $ARGUMENTS.",
        },
    )
    assert moved.status_code == 400


def test_prompt_store_rejects_unknown_project(tmp_path: Path):
    settings = Settings(home=tmp_path / "home")
    store = PromptStore(settings)
    try:
        store.create(
            {
                "scope": "project",
                "projectId": "missing",
                "kind": "snippet",
                "title": "x",
                "body": "x",
            }
        )
    except ValueError as exc:
        assert "项目" in str(exc)
    else:
        raise AssertionError("expected unknown project error")