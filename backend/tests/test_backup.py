from pathlib import Path

from agentboard.config import Settings
from agentboard.services.backup import BackupStore


def _settings(tmp_path: Path) -> Settings:
    return Settings(home=tmp_path / "home")


def test_rollback_restores_existing_file(tmp_path: Path):
    settings = _settings(tmp_path)
    target = tmp_path / "agent.md"
    target.write_text("old", encoding="utf-8")

    store = BackupStore(settings)
    entry = store.snapshot([target], "save-agent", "global:demo", owned_key=("global", "demo"))
    target.write_text("new", encoding="utf-8")

    result = store.rollback(entry["id"])

    assert target.read_text(encoding="utf-8") == "old"
    assert result["restored"] == [str(target)]
    assert "global:demo" in store.owned()["global"]


def test_rollback_deletes_file_that_did_not_exist(tmp_path: Path):
    settings = _settings(tmp_path)
    target = tmp_path / "fresh.md"

    store = BackupStore(settings)
    entry = store.snapshot([target], "save-agent", "global:fresh")
    target.write_text("created", encoding="utf-8")

    store.rollback(entry["id"])

    assert not target.exists()


def test_manifest_is_newest_first(tmp_path: Path):
    settings = _settings(tmp_path)
    store = BackupStore(settings)
    first = store.snapshot([tmp_path / "a.md"], "op", "a")
    second = store.snapshot([tmp_path / "b.md"], "op", "b")

    ids = [item["id"] for item in store.list()]

    assert ids[0] == second["id"]
    assert ids[1] == first["id"]