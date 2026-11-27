import http.server
import threading
import zipfile
from pathlib import Path

import pytest

from agentboard.services.skills import (
    _find_skill_root,
    _safe_extract_zip,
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