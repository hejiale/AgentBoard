"""Skill helpers and remote skill fetching.

Remote skills are copied as static files only. Nothing fetched from the network
is executed, and archives are extracted with explicit path/size guards.
"""

from __future__ import annotations

import os
import re
import shutil
import tarfile
import tempfile
import time
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import unquote, urlsplit

import httpx
import yaml

from agentboard.services.frontmatter import split_frontmatter
from agentboard.services.text_clean import looks_corrupted, strip_control_chars

MAX_DOWNLOAD_BYTES = 25 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 40 * 1024 * 1024
MAX_ARCHIVE_FILES = 800
USER_AGENT = "AgentBoard/0.1 (+local skill importer)"
SCRIPT_SUFFIXES = {
    ".sh",
    ".bash",
    ".zsh",
    ".ps1",
    ".bat",
    ".cmd",
    ".py",
    ".js",
    ".mjs",
    ".cjs",
    ".ts",
    ".exe",
    ".dll",
    ".msi",
}
COPY_IGNORE = shutil.ignore_patterns(
    ".git", ".github", "node_modules", "__pycache__", "*.pyc", ".DS_Store"
)

SKILL_DIR_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def validate_dir_name(value: str) -> str:
    value = value.strip()
    if not SKILL_DIR_RE.match(value) or value in {".", ".."}:
        raise ValueError("Skill 目录只能包含字母、数字、点、下划线、短横线，且不能以特殊字符开头")
    return value


def validate_subpath(value: str | None) -> str | None:
    if not value:
        return None
    normalized = value.replace("\\", "/").strip().strip("/")
    if not normalized:
        return None
    parts = PurePosixPath(normalized).parts
    if any(part in {"", ".", ".."} for part in parts):
        raise ValueError("远程子目录路径不合法")
    if re.match(r"^[A-Za-z]:", normalized):
        raise ValueError("远程子目录路径不合法")
    return "/".join(parts)


def description_zh_of(meta: dict[str, Any]) -> str:
    """Read a Chinese description from common frontmatter conventions."""
    for key in ("description_zh", "descriptionZh", "description-zh", "description_zh_cn"):
        value = meta.get(key)
        if value:
            return str(value).strip()
    metadata = meta.get("metadata")
    if isinstance(metadata, dict):
        opencode = metadata.get("opencode")
        if isinstance(opencode, dict):
            for key in ("description_zh", "descriptionZh", "description-zh"):
                value = opencode.get(key)
                if value:
                    return str(value).strip()
    return ""


def read_skill_bytes(path: Path) -> bytes:
    """Read a skill file without trusting stale Windows stream-size metadata.

    On Windows a file written by another process can briefly report a
    ``:$DATA`` stream larger than its logical size.  ``Path.read_bytes`` then
    occasionally returns the extra allocated-but-uninitialised tail, which
    decodes as replacement characters.  Reading in chunks and trimming to the
    logical file size keeps the real content and drops that stale tail.
    """

    chunks: list[bytes] = []
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(256 * 1024)
            if not chunk:
                break
            chunks.append(chunk)
    data = b"".join(chunks)
    try:
        size = path.stat().st_size
    except OSError:
        return data
    if size >= 0 and len(data) > size:
        return data[:size]
    return data


def read_skill_text(path: Path) -> str:
    data = read_skill_bytes(path)
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return strip_control_chars(data.decode(encoding))
        except UnicodeDecodeError:
            continue
    return strip_control_chars(data.decode("utf-8", errors="replace"))


def read_skill_markdown(path: Path) -> tuple[dict[str, Any], str]:
    meta, body, _ = split_frontmatter(read_skill_text(path))
    return meta, body


def read_skill_document(
    path: Path,
) -> tuple[dict[str, Any], str, bool, bool]:
    """Return ``(frontmatter, body, had_frontmatter, corrupted)``.

    ``corrupted`` marks the replacement-character pattern produced when a
    broken file stream is decoded as UTF-8.  Callers use it to warn instead of
    silently showing (or saving) garbage.
    """

    text = read_skill_text(path)
    meta, body, had_frontmatter = split_frontmatter(text)
    return meta, body, had_frontmatter, looks_corrupted(text)


def build_skill_markdown(meta: dict[str, Any], body: str) -> str:
    frontmatter = yaml.safe_dump(
        meta,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
    ).rstrip()
    return f"---\n{frontmatter}\n---\n\n{strip_control_chars(body).strip()}\n"


def write_skill_markdown(path: Path, meta: dict[str, Any], body: str) -> None:
    """Atomically replace a skill file with a clean, fully written stream."""

    text = build_skill_markdown(meta, body)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
    )
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        for attempt in range(6):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.05 * (attempt + 1))
    finally:
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass


def default_skill_dir(meta: dict[str, Any], source_dir: str) -> str:
    raw = str(meta.get("name") or source_dir or "skill")
    candidate = re.sub(r"[^A-Za-z0-9._-]+", "-", raw.lower()).strip("-._")
    if not candidate or not candidate[0].isalnum():
        candidate = re.sub(r"[^A-Za-z0-9._-]+", "-", source_dir.lower()).strip("-._")
    return validate_dir_name(candidate[:64] or "skill")


@dataclass
class FetchedSkill:
    root: Path
    source: str
    name: str
    description: str
    description_zh: str = ""
    warnings: list[str] = field(default_factory=list)


def _github_parts(url: str) -> tuple[str, str, str | None, str | None, str | None] | None:
    parsed = urlsplit(url)
    if parsed.netloc.lower() not in {"github.com", "www.github.com"}:
        return None
    parts = [unquote(part) for part in parsed.path.split("/") if part]
    if len(parts) < 2:
        return None
    owner, repo = parts[0], parts[1]
    if repo.endswith(".git"):
        repo = repo[:-4]
    rest = parts[2:]
    if not rest:
        return owner, repo, None, None, None
    kind = rest[0]
    if kind == "tree" and len(rest) >= 2:
        return owner, repo, "tree", rest[1], "/".join(rest[2:]) or None
    if kind == "blob" and len(rest) >= 3:
        return owner, repo, "blob", rest[1], "/".join(rest[2:])
    return None


def _download(client: httpx.Client, url: str, target: Path) -> str:
    content_type = ""
    total = 0
    try:
        with client.stream("GET", url) as response:
            response.raise_for_status()
            content_type = response.headers.get("content-type", "").lower()
            with target.open("wb") as handle:
                for chunk in response.iter_bytes():
                    total += len(chunk)
                    if total > MAX_DOWNLOAD_BYTES:
                        raise ValueError("远程内容超过 25MB 限制，已停止导入")
                    handle.write(chunk)
    except httpx.HTTPError as exc:
        raise ValueError(f"下载远程 Skill 失败：{exc}") from exc
    return content_type


def _safe_extract_zip(archive: Path, target: Path) -> None:
    with zipfile.ZipFile(archive) as bundle:
        infos = [info for info in bundle.infolist() if not info.is_dir()]
        if len(infos) > MAX_ARCHIVE_FILES:
            raise ValueError(f"压缩包文件数超过 {MAX_ARCHIVE_FILES} 个，已停止导入")
        total = 0
        for info in infos:
            name = info.filename.replace("\\", "/")
            path = PurePosixPath(name)
            if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
                raise ValueError("压缩包包含不安全的路径，已停止导入")
            if re.match(r"^[A-Za-z]:", name):
                raise ValueError("压缩包包含不安全的盘符路径，已停止导入")
            mode = info.external_attr >> 16
            if mode & 0o170000 == 0o120000:
                # GitHub archives can contain symlinks; copying them would be
                # unsafe, so skip them instead of rejecting the whole skill.
                continue
            total += info.file_size
            if total > MAX_UNCOMPRESSED_BYTES:
                raise ValueError("压缩包解压后超过 40MB 限制，已停止导入")
            destination = target / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(info) as source, destination.open("wb") as handle:
                shutil.copyfileobj(source, handle)


def _safe_extract_tar(archive: Path, target: Path) -> None:
    with tarfile.open(archive) as bundle:
        members = [member for member in bundle.getmembers() if member.isfile()]
        if len(members) > MAX_ARCHIVE_FILES:
            raise ValueError(f"压缩包文件数超过 {MAX_ARCHIVE_FILES} 个，已停止导入")
        total = 0
        for member in members:
            name = member.name.replace("\\", "/")
            path = PurePosixPath(name)
            if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
                raise ValueError("压缩包包含不安全的路径，已停止导入")
            if member.issym() or member.islnk():
                # Skip links; never materialize them into the imported skill.
                continue
            total += member.size
            if total > MAX_UNCOMPRESSED_BYTES:
                raise ValueError("压缩包解压后超过 40MB 限制，已停止导入")
            source = bundle.extractfile(member)
            if source is None:
                continue
            destination = target / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            with source, destination.open("wb") as handle:
                shutil.copyfileobj(source, handle)


def _repo_root(extracted: Path) -> Path:
    children = list(extracted.iterdir())
    if len(children) == 1 and children[0].is_dir() and not (extracted / "SKILL.md").exists():
        return children[0]
    return extracted


def _find_skill_root(repo_root: Path, subpath: str | None) -> Path:
    base = repo_root
    if subpath:
        candidate = (repo_root / subpath).resolve()
        if repo_root.resolve() not in candidate.parents and candidate != repo_root.resolve():
            raise ValueError("远程子目录路径不合法")
        base = candidate
    if base.is_file():
        if base.name.lower() != "skill.md":
            raise ValueError("远程地址指向的不是 SKILL.md")
        return base.parent
    if not base.is_dir():
        raise ValueError(f"远程目录不存在：{subpath}")
    direct = base / "SKILL.md"
    if direct.is_file():
        return base
    matches = sorted(base.rglob("SKILL.md"))
    if not matches:
        raise ValueError("远程内容里没有找到 SKILL.md")
    if len(matches) > 1:
        options = ", ".join(
            match.parent.relative_to(repo_root).as_posix() for match in matches[:8]
        )
        raise ValueError(f"找到多个 SKILL.md，请填写子目录：{options}")
    return matches[0].parent


def _scan_scripts(root: Path) -> list[str]:
    warnings: list[str] = []
    scripts = [
        path
        for path in root.rglob("*")
        if path.is_file() and path.suffix.lower() in SCRIPT_SUFFIXES
    ]
    if scripts:
        warnings.append(
            f"包含 {len(scripts)} 个脚本/可执行文件，AgentBoard 只复制不执行；使用前请自行审查。"
        )
    if (root / "package.json").is_file():
        warnings.append("包含 package.json，AgentBoard 不会自动安装依赖或执行 npm 脚本。")
    return warnings


def _github_archive_url(client: httpx.Client, owner: str, repo: str, ref: str | None) -> str:
    if ref:
        return f"https://codeload.github.com/{owner}/{repo}/zip/{ref}"
    try:
        response = client.get(
            f"https://api.github.com/repos/{owner}/{repo}",
            headers={"Accept": "application/vnd.github+json"},
        )
        if response.status_code == 200:
            default_branch = response.json().get("default_branch")
            if default_branch:
                return f"https://codeload.github.com/{owner}/{repo}/zip/{default_branch}"
    except httpx.HTTPError:
        pass
    for branch in ("main", "master"):
        try:
            response = client.head(f"https://codeload.github.com/{owner}/{repo}/zip/{branch}")
            if response.status_code < 400:
                return f"https://codeload.github.com/{owner}/{repo}/zip/{branch}"
        except httpx.HTTPError:
            continue
    raise ValueError("无法确定 GitHub 仓库的默认分支，请改用带 /tree/<分支> 的目录地址")


@contextmanager
def remote_skill(url: str, subpath: str | None = None) -> Iterator[FetchedSkill]:
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("只支持 http/https 远程地址")
    subpath = validate_subpath(subpath)
    is_local = parsed.hostname in {"127.0.0.1", "localhost", "::1"}
    temp = Path(tempfile.mkdtemp(prefix="agentboard-skill-"))
    try:
        with httpx.Client(
            timeout=httpx.Timeout(30.0, connect=15.0),
            follow_redirects=True,
            trust_env=not is_local,
            headers={"User-Agent": USER_AGENT},
        ) as client:
            github = _github_parts(url)
            lower_path = unquote(parsed.path).lower()
            single_file = False
            root: Path
            if github and github[2] == "blob":
                owner, repo, _, ref, path = github
                if not ref or not path:
                    raise ValueError("GitHub 文件地址缺少分支或路径")
                raw_url = f"https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{path}"
                single = temp / "download"
                _download(client, raw_url, single)
                skill_dir = temp / "skill"
                skill_dir.mkdir()
                shutil.copyfile(single, skill_dir / "SKILL.md")
                root = skill_dir
                single_file = True
            elif github and github[2] == "tree":
                owner, repo, _, ref, path = github
                archive = temp / "repo.zip"
                _download(client, _github_archive_url(client, owner, repo, ref), archive)
                extracted = temp / "extracted"
                extracted.mkdir()
                try:
                    _safe_extract_zip(archive, extracted)
                except zipfile.BadZipFile as exc:
                    raise ValueError("下载的 GitHub 归档不是有效 zip 文件") from exc
                root = _find_skill_root(_repo_root(extracted), path or subpath)
            elif github:
                owner, repo, _, _, _ = github
                archive = temp / "repo.zip"
                _download(client, _github_archive_url(client, owner, repo, None), archive)
                extracted = temp / "extracted"
                extracted.mkdir()
                try:
                    _safe_extract_zip(archive, extracted)
                except zipfile.BadZipFile as exc:
                    raise ValueError("下载的 GitHub 归档不是有效 zip 文件") from exc
                root = _find_skill_root(_repo_root(extracted), subpath)
            else:
                download = temp / "download"
                content_type = _download(client, url, download)
                if lower_path.endswith((".zip",)) or "zip" in content_type:
                    extracted = temp / "extracted"
                    extracted.mkdir()
                    try:
                        _safe_extract_zip(download, extracted)
                    except zipfile.BadZipFile as exc:
                        raise ValueError("远程文件不是有效 zip 压缩包") from exc
                    root = _find_skill_root(_repo_root(extracted), subpath)
                elif lower_path.endswith((".tar.gz", ".tgz")):
                    extracted = temp / "extracted"
                    extracted.mkdir()
                    try:
                        _safe_extract_tar(download, extracted)
                    except tarfile.TarError as exc:
                        raise ValueError("远程文件不是有效 tar 压缩包") from exc
                    root = _find_skill_root(_repo_root(extracted), subpath)
                else:
                    if "text/html" in content_type:
                        raise ValueError(
                            "该地址返回的是网页，请改用 GitHub 目录、SKILL.md 原始文件或 zip 地址"
                        )
                    skill_dir = temp / "skill"
                    skill_dir.mkdir()
                    shutil.copyfile(download, skill_dir / "SKILL.md")
                    root = skill_dir
                    single_file = True

            skill_file = root / "SKILL.md"
            if not skill_file.is_file():
                raise ValueError("导入内容缺少 SKILL.md")
            meta, _ = read_skill_markdown(skill_file)
            warnings = _scan_scripts(root)
            if single_file:
                warnings.append("只导入了单个 SKILL.md，同级引用文件未包含在内。")
            yield FetchedSkill(
                root=root,
                source=url,
                name=str(meta.get("name") or root.name),
                description=str(meta.get("description") or ""),
                description_zh=description_zh_of(meta),
                warnings=warnings,
            )
    finally:
        shutil.rmtree(temp, ignore_errors=True)