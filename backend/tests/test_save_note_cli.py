import argparse
import json

from agentboard import main
from agentboard.config import Settings
from agentboard.services.knowledge import KnowledgeStore


def test_save_note_cli_writes_standalone_note(tmp_path, monkeypatch, capsys):
    settings = Settings(home=tmp_path / "home")
    project_dir = tmp_path / "demo-project"
    project_dir.mkdir()
    project = settings.add_project(str(project_dir), "demo")

    note_file = tmp_path / "final.md"
    note_file.write_text(
        "# 最终排查记录\n\n根因：createApp 没有判空，接口返回 500。",
        encoding="utf-8",
    )

    monkeypatch.setattr(main, "Settings", lambda: settings)
    args = argparse.Namespace(
        file=str(note_file),
        title="最终排查记录",
        project=project["id"],
        project_path="",
        run_id="",
        author="api-doctor",
        json=True,
    )

    main.run_save_note(args)

    payload = json.loads(capsys.readouterr().out)
    assert payload["standalone"] is True
    assert payload["documentId"].startswith("note:")

    store = KnowledgeStore(settings)
    result = store.search("最终排查记录", project_id=project["id"])
    assert result["count"] >= 1
    assert any(hit["sourceType"] == "annotation" for hit in result["hits"])
    assert any("createApp" in hit["snippet"] for hit in result["hits"])