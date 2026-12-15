import json
from pathlib import Path

from agentboard.config import Settings
from agentboard.services.agent_profiles import default_profile, read_profile
from agentboard.services.backup import BackupStore
from agentboard.services.opencode import OpenCodeService
from agentboard.services.text_read import read_json_object, read_text_safe

#: Same signature as the DLP / EDR stream that broke the dashboard:
#: ``'utf-8' codec can't decode byte 0x88 in position 0``.
BROKEN_STREAM = b"\x88\x00\x01\x02not-utf8"


def test_read_text_safe_decodes_utf8(tmp_path: Path):
    path = tmp_path / "agent.md"
    path.write_text("---\ndescription: 中文\n---\n", encoding="utf-8", newline="\n")

    assert read_text_safe(path).startswith("---\ndescription: 中文")


def test_read_text_safe_falls_back_to_gb18030(tmp_path: Path):
    path = tmp_path / "legacy.md"
    path.write_bytes("中文内容".encode("gb18030"))

    assert "中文内容" in read_text_safe(path)


def test_read_text_safe_never_raises_on_broken_stream(tmp_path: Path):
    path = tmp_path / "broken.md"
    path.write_bytes(BROKEN_STREAM)

    assert "not-utf8" in read_text_safe(path)


def test_read_json_object_returns_none_for_broken_stream(tmp_path: Path):
    path = tmp_path / "broken.agentboard.json"
    path.write_bytes(BROKEN_STREAM)

    assert read_json_object(path) is None


def test_read_profile_falls_back_to_defaults(tmp_path: Path):
    agent = tmp_path / "demo.md"
    agent.write_text("---\ndescription: demo\n---\n", encoding="utf-8")
    (tmp_path / "demo.agentboard.json").write_bytes(BROKEN_STREAM)

    assert read_profile(agent) == default_profile()


def test_read_profile_parses_valid_sidecar(tmp_path: Path):
    agent = tmp_path / "demo.md"
    agent.write_text("---\ndescription: demo\n---\n", encoding="utf-8")
    (tmp_path / "demo.agentboard.json").write_text(
        json.dumps({"capabilities": ["debug"], "triggers": ["报错"], "owner": "hejia"}),
        encoding="utf-8",
    )

    profile = read_profile(agent)

    assert profile["capabilities"] == ["debug"]
    assert profile["owner"] == "hejia"


def test_unreadable_manifest_does_not_break_history(tmp_path: Path):
    settings = Settings(home=tmp_path / "home")
    store = BackupStore(settings)
    settings.manifest_path.write_bytes(BROKEN_STREAM)

    assert store.list() == []
    assert store.snapshot([tmp_path / "a.md"], "op", "a")["id"]


def test_unreadable_project_overlay_is_ignored(tmp_path: Path):
    settings = Settings(home=tmp_path / "home")
    (settings.home / "project-overlay.json").write_bytes(BROKEN_STREAM)
    opencode = OpenCodeService(settings, BackupStore(settings))

    overlay = opencode._read_overlay()

    assert overlay["items"] == []
    assert overlay["activeProjectId"] == ""
