from pathlib import Path

from fastapi.testclient import TestClient

from agentboard.app import create_app
from agentboard.config import Settings


def test_integrations_survives_non_utf8_opencode_config(tmp_path: Path):
    home = tmp_path / "home"
    config_dir = home / "opencode"
    config_dir.mkdir(parents=True)
    (config_dir / "opencode.jsonc").write_bytes(b"\x88\x00not-utf8")
    settings = Settings(home=home)
    settings.update({"opencodeConfigDir": str(config_dir)})
    app = create_app(settings)
    app.state.opencode.mcp_list = lambda: {"ok": True, "raw": "stub"}
    client = TestClient(app, headers={"x-agentboard-token": settings.token})

    response = client.get("/api/integrations")

    assert response.status_code == 200, response.text
    assert response.json()["plugin"]["configured"] is False