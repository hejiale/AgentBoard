import json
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
    return app, settings, project


def test_scan_rejects_unknown_project(tmp_path: Path):
    app, settings, _ = _app(tmp_path)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})

    response = client.post(
        "/api/browser/scan",
        json={"url": "http://127.0.0.1:3010/", "projectId": "missing"},
    )

    assert response.status_code == 400
    assert "项目" in response.json()["detail"]


def test_scan_forwards_project_and_credentials(tmp_path: Path, monkeypatch):
    app, settings, project = _app(tmp_path)
    captured: dict = {}

    async def fake_start(url: str, **kwargs):
        captured.update({"url": url, **kwargs})
        return {"id": "scan-test", "state": "running", "url": url}

    monkeypatch.setattr(app.state.browser, "start_scan", fake_start)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})

    response = client.post(
        "/api/browser/scan",
        json={
            "url": "http://127.0.0.1:3010/",
            "projectId": settings.active_project_id,
            "username": " demo ",
            "password": "secret",
            "width": 1280,
            "height": 800,
            "maxPages": 12,
        },
    )

    assert response.status_code == 200, response.text
    assert captured["url"] == "http://127.0.0.1:3010/"
    assert captured["project"]["id"] == settings.active_project_id
    assert captured["project"]["path"] == str(project.resolve())
    assert captured["username"] == "demo"
    assert captured["password"] == "secret"
    assert captured["max_pages"] == 12


def test_scan_screenshot_survives_restart_via_report_json(tmp_path: Path):
    app, settings, _ = _app(tmp_path)
    log_dir = settings.logs_dir / "browser-lab" / "scan-restart"
    shot_dir = tmp_path / "shots-restart"
    log_dir.mkdir(parents=True)
    shot_dir.mkdir()
    (shot_dir / "page-01.png").write_bytes(b"restored-png")
    (log_dir / "report.json").write_text(
        json.dumps({"id": "scan-restart", "screenshotDir": str(shot_dir)}),
        encoding="utf-8",
    )
    app.state.browser._scan_reports.clear()

    anonymous = TestClient(app)
    image = anonymous.get("/api/browser/scans/scan-restart/shots/page-01.png")

    assert image.status_code == 200
    assert image.content == b"restored-png"


def test_unknown_api_returns_json_404_instead_of_spa_fallback(tmp_path: Path):
    app, settings, _ = _app(tmp_path)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})

    get_response = client.get("/api/browser/does-not-exist")
    post_response = client.post("/api/browser/does-not-exist", json={})

    assert get_response.status_code == 404
    assert "接口不存在" in get_response.json()["detail"]
    assert post_response.status_code == 404
    assert "接口不存在" in post_response.json()["detail"]


def test_scan_screenshot_is_public_but_reveal_needs_token(
    tmp_path: Path, monkeypatch
):
    app, settings, _ = _app(tmp_path)
    log_dir = tmp_path / "logs"
    shot_dir = tmp_path / "shots"
    log_dir.mkdir()
    shot_dir.mkdir()
    (shot_dir / "page-01.png").write_bytes(b"png-bytes")
    app.state.browser._scan_reports["scan-test"] = {"logs": log_dir, "shots": shot_dir}
    monkeypatch.setattr(app.state.browser, "reveal_scan", lambda _scan_id, _kind="logs": None)

    anonymous = TestClient(app)
    image = anonymous.get("/api/browser/scans/scan-test/shots/page-01.png")
    assert image.status_code == 200
    assert image.content == b"png-bytes"

    assert anonymous.post("/api/browser/scans/scan-test/reveal").status_code == 401
    authorized = TestClient(app, headers={"x-agentboard-token": settings.token})
    assert authorized.post("/api/browser/scans/scan-test/reveal").status_code != 401