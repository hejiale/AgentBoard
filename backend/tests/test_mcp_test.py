from __future__ import annotations

from pathlib import Path

from agentboard import mcp_test


def test_mcp_test_runner_receives_knowledge_store(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("AGENTBOARD_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(mcp_test, "_settings", None)
    monkeypatch.setattr(mcp_test, "_store", None)
    monkeypatch.setattr(mcp_test, "_browser", None)
    monkeypatch.setattr(mcp_test, "_knowledge", None)
    monkeypatch.setattr(mcp_test, "_runner", None)

    _, _, runner = mcp_test._services()

    assert runner.knowledge is not None
    assert runner.knowledge.settings.home == tmp_path / "home"