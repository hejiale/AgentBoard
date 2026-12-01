"""URL helpers for Browser Lab automatic page discovery.

The crawler stays on the same origin as the entry URL, ignores static assets,
and skips links that look like session or destructive actions.
"""

from __future__ import annotations

import posixpath
from urllib.parse import urljoin, urlsplit, urlunsplit

DEFAULT_PORTS = {"http": 80, "https": 443}

STATIC_EXTENSIONS = {
    ".7z",
    ".avi",
    ".bmp",
    ".css",
    ".csv",
    ".doc",
    ".docx",
    ".eot",
    ".gif",
    ".gz",
    ".ico",
    ".jpeg",
    ".jpg",
    ".js",
    ".json",
    ".map",
    ".m4a",
    ".mov",
    ".mp3",
    ".mp4",
    ".pdf",
    ".png",
    ".ppt",
    ".pptx",
    ".rar",
    ".rss",
    ".svg",
    ".tar",
    ".tgz",
    ".ttf",
    ".txt",
    ".wav",
    ".webm",
    ".webp",
    ".woff",
    ".woff2",
    ".xls",
    ".xlsx",
    ".xml",
    ".zip",
}

SKIP_PATH_SEGMENTS = {
    "delete",
    "destroy",
    "exit",
    "log-out",
    "logout",
    "remove",
    "sign-out",
    "signout",
}

SKIP_LINK_WORDS = (
    "退出",
    "登出",
    "注销",
    "log out",
    "logout",
    "sign out",
    "signout",
    "sign-out",
)


def _origin_tuple(parsed) -> tuple[str, str, int]:
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    try:
        port = parsed.port or DEFAULT_PORTS.get(scheme, 0)
    except ValueError:
        port = 0
    return scheme, host, port


def origin_key(url: str) -> tuple[str, str, int]:
    """Return a comparable (scheme, host, port) tuple for a URL."""
    try:
        parsed = urlsplit(url)
    except ValueError:
        return "", "", 0
    return _origin_tuple(parsed)


def normalize_url(raw: str | None, base_url: str | None = None) -> str | None:
    """Normalize an http(s) URL so the crawler does not visit duplicates."""
    text = (raw or "").strip()
    if not text:
        return None
    if text.startswith("//"):
        text = f"https:{text}"
    try:
        parsed = urlsplit(urljoin(base_url, text) if base_url else text)
    except ValueError:
        return None
    scheme = parsed.scheme.lower()
    if scheme not in DEFAULT_PORTS or not parsed.netloc:
        return None
    host = (parsed.hostname or "").lower()
    if not host:
        return None
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    try:
        port = parsed.port
    except ValueError:
        return None
    netloc = host if port in (None, DEFAULT_PORTS[scheme]) else f"{host}:{port}"
    path = parsed.path or "/"
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/") or "/"
    # Keep hash routes (#/foo, #!/foo), but drop decorative anchors (#section).
    fragment = parsed.fragment
    if fragment and not (fragment.startswith("/") or fragment.startswith("!")):
        fragment = ""
    return urlunsplit((scheme, netloc, path, parsed.query, fragment))


def is_skippable_link_text(text: str | None) -> bool:
    lowered = (text or "").strip().lower()
    if not lowered:
        return False
    return any(word in lowered for word in SKIP_LINK_WORDS)


def scan_candidate(
    raw: str | None,
    base_url: str | None,
    origin: tuple[str, str, int],
) -> str | None:
    """Return a normalized same-origin page URL, or None if it should be skipped."""
    normalized = normalize_url(raw, base_url)
    if normalized is None or origin_key(normalized) != origin:
        return None
    parsed = urlsplit(normalized)
    if posixpath.splitext(parsed.path.lower())[1] in STATIC_EXTENSIONS:
        return None
    segments = [segment for segment in parsed.path.lower().split("/") if segment]
    if any(segment in SKIP_PATH_SEGMENTS for segment in segments):
        return None
    blob = f"{parsed.path}?{parsed.query}".lower()
    if any(word in blob for word in ("logout", "signout", "sign-out")):
        return None
    return normalized