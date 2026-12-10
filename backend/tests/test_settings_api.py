import json
from pathlib import Path

from fastapi.testclient import TestClient

from agentboard.app import create_app
from agentboard.config import Settings


def _client(tmp_path: Path, monkeypatch) -> tuple[TestClient, Settings]:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localapp"))
    monkeypatch.delenv("AGENTBOARD_HOME", raising=False)
    settings = Settings(home=tmp_path / "home")
    app = create_app(settings)
    return TestClient(app, headers={"x-agentboard-token": settings.token}), settings


def test_session_and_settings_expose_local_build_info(tmp_path: Path, monkeypatch):
    client, settings = _client(tmp_path, monkeypatch)

    session = client.get("/api/session").json()
    assert session["appVersion"]
    assert session["backendPort"] == 8787
    assert session["dataDir"] == str(settings.home)

    payload = client.get("/api/settings").json()
    assert payload["dataDir"] == str(settings.home)
    assert payload["homeSource"] == "explicit"
    assert payload["envHome"] == ""


def test_data_dir_change_writes_launcher_and_requires_restart(tmp_path: Path, monkeypatch):
    client, settings = _client(tmp_path, monkeypatch)
    target = tmp_path / "moved-home"

    result = client.put("/api/settings", json={"dataDir": str(target)}).json()
    assert result["restartRequired"] is True

    launcher = tmp_path / "localapp" / "AgentBoard" / "launcher.json"
    assert json.loads(launcher.read_text(encoding="utf-8"))["home"] == str(target.resolve())
    assert settings.home != target

    restarted = Settings()
    assert restarted.home == target.resolve()
    assert restarted.home_source == "launcher"


def test_logs_tail_and_unknown_reveal_kind(tmp_path: Path, monkeypatch):
    client, settings = _client(tmp_path, monkeypatch)
    log = settings.logs_dir / "agentboard.log"
    log.write_text("\n".join(f"line{i}" for i in range(30)) + "\n", encoding="utf-8")

    result = client.get("/api/logs?name=agentboard&lines=20").json()
    assert result["exists"] is True
    assert result["text"].splitlines()[0] == "line10"
    assert result["text"].splitlines()[-1] == "line29"

    response = client.post("/api/reveal/not-a-kind")
    assert response.status_code == 400


def test_generation_model_setting_round_trip(tmp_path: Path, monkeypatch):
    client, settings = _client(tmp_path, monkeypatch)

    ok = client.put(
        "/api/settings",
        json={"generationModel": "alibaba-token-plan-cn/qwen3.8-max"},
    )
    assert ok.status_code == 200, ok.text
    assert (
        ok.json()["settings"]["generationModel"]
        == "alibaba-token-plan-cn/qwen3.8-max"
    )
    assert settings.generation_model == "alibaba-token-plan-cn/qwen3.8-max"

    cleared = client.put("/api/settings", json={"generationModel": ""})
    assert cleared.status_code == 200, cleared.text
    assert settings.generation_model == ""

    invalid = client.put("/api/settings", json={"generationModel": "not-a-model"})
    assert invalid.status_code == 422
    assert "provider/model" in invalid.text