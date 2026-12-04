import http.server
import threading
import zipfile
from pathlib import Path

import pytest

from agentboard.config import Settings
from agentboard.services.backup import BackupStore
from agentboard.services.opencode import OpenCodeService
from agentboard.services.skills import (
    _find_skill_root,
    _safe_extract_zip,
    read_skill_document,
    remote_skill,
    validate_dir_name,
    validate_subpath,
)


def test_validate_dir_and_subpath():
    assert validate_dir_name("my-skill") == "my-skill"
    with pytest.raises(ValueError):
        validate_dir_name("../escape")
    assert validate_subpath("skills\\demo") == "skills/demo"
    with pytest.raises(ValueError):
        validate_subpath("skills/../escape")


def test_read_skill_document_flags_corrupted_body(tmp_path: Path):
    healthy = tmp_path / "healthy.md"
    healthy.write_text(
        "---\nname: Healthy\ndescription: ok\n---\n\n正常正文。\n", encoding="utf-8"
    )
    meta, body, had_frontmatter, corrupted = read_skill_document(healthy)
    assert meta["name"] == "Healthy"
    assert had_frontmatter is True
    assert corrupted is False
    assert "正常正文。" in body

    broken = tmp_path / "broken.md"
    broken.write_text("\ufffd" * 100, encoding="utf-8")
    _, _, _, corrupted = read_skill_document(broken)
    assert corrupted is True


def test_normalize_synced_skills_rewrites_from_clean_source(tmp_path: Path):
    settings = Settings(home=tmp_path / "home")
    service = OpenCodeService(settings, BackupStore(settings))
    source = tmp_path / "project" / "skills" / "demo" / "SKILL.md"
    source.parent.mkdir(parents=True)
    source.write_text(
        "---\nname: Demo\ndescription: healthy\n---\n\n正常正文。\n", encoding="utf-8"
    )
    target = tmp_path / "store" / "skills" / "demo" / "SKILL.md"
    target.parent.mkdir(parents=True)
    target.write_text("\ufffd" * 80, encoding="utf-8")

    repaired, corrupted = service._normalize_synced_skills(
        [
            {
                "kind": "skills",
                "name": "demo",
                "status": "same",
                "source": str(source.parent),
                "target": str(target.parent),
            }
        ]
    )

    assert corrupted == []
    assert len(repaired) == 1
    assert repaired[0]["backupId"]
    _, body, _, corrupted_flag = read_skill_document(target)
    assert corrupted_flag is False
    assert "正常正文。" in body


def test_find_skill_root_reports_ambiguous_candidates(tmp_path: Path):
    (tmp_path / "skills" / "one").mkdir(parents=True)
    (tmp_path / "skills" / "one" / "SKILL.md").write_text("---\nname: one\n---\n", encoding="utf-8")
    (tmp_path / "skills" / "two").mkdir(parents=True)
    (tmp_path / "skills" / "two" / "SKILL.md").write_text("---\nname: two\n---\n", encoding="utf-8")

    with pytest.raises(ValueError, match="多个 SKILL.md"):
        _find_skill_root(tmp_path, None)
    assert _find_skill_root(tmp_path, "skills/two").name == "two"


def test_safe_extract_rejects_path_traversal(tmp_path: Path):
    archive = tmp_path / "bad.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("../escape.txt", "bad")

    with pytest.raises(ValueError, match="不安全"):
        _safe_extract_zip(archive, tmp_path / "extracted")


def _serve(directory: Path):
    handler = lambda *args, **kwargs: http.server.SimpleHTTPRequestHandler(  # noqa: E731
        *args, directory=str(directory), **kwargs
    )
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def test_remote_skill_downloads_zip_and_locates_skill(tmp_path: Path):
    source = tmp_path / "serve"
    source.mkdir()
    archive = source / "skills.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr(
            "repo-main/skills/demo/SKILL.md",
            "---\nname: Demo\ndescription: Downloaded demo.\n---\n\nDo it.\n",
        )
        bundle.writestr("repo-main/skills/demo/references/notes.md", "notes\n")

    server = _serve(source)
    try:
        port = server.server_address[1]
        with remote_skill(f"http://127.0.0.1:{port}/skills.zip", "skills/demo") as fetched:
            assert fetched.name == "Demo"
            assert fetched.description == "Downloaded demo."
            assert (fetched.root / "references" / "notes.md").read_text(
                encoding="utf-8"
            ) == "notes\n"
    finally:
        server.shutdown()
        server.server_close()