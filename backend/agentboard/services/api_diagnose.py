"""Screenshot OCR -> API endpoint -> page / history diagnosis."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from agentboard.config import Settings
from agentboard.services.api_index import ApiIndexStore
from agentboard.services.knowledge import KnowledgeStore, redact_secrets
from agentboard.services.ocr import ocr_image

HTTP_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}
_METHOD_RE = re.compile(r"\b(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)\b", re.IGNORECASE)
_URL_RE = re.compile(r"https?://[^\s\"'<>]+", re.IGNORECASE)
_PATH_RE = re.compile(r"(?<![\w.])/[A-Za-z0-9_\-./{}:]+")
_STATUS_RE = re.compile(r"\b([45]\d{2})\b")
_STATUS_LOOSE_RE = re.compile(r"(?<!\d)([45][0-9oO]{2})(?![0-9])")
_HTTP_STATUS_RE = re.compile(
    r"\bHTTP(?:/\d(?:\.\d+)?)?\s+([45]\d{2})\b", re.IGNORECASE
)
_REQUEST_METHOD_RE = re.compile(
    r"(?:request\s*method|method|请求方法|方法)\s*[:：]\s*([A-Z]+)",
    re.IGNORECASE,
)
_OPERATION_RE = re.compile(
    r"(?:operationId|operation\s*id|接口名|operation)\s*[:：]\s*([A-Za-z_][A-Za-z0-9_]*)",
    re.IGNORECASE,
)
_ERROR_HINT_RE = re.compile(
    r"(error|failed|failure|timeout|timed out|exception|axios|network\s*error|"
    r"uncaught|错误|失败|超时|异常|报错|接口)",
    re.IGNORECASE,
)
_WORD_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9_]{5,}\b")
_CURL_RE = re.compile(r"\bcurl(?:\.exe)?\b", re.IGNORECASE)
_CURL_METHOD_RE = re.compile(
    r"\bcurl(?:\.exe)?\b[^\n]*?(?:-X|--request)\s+([A-Z]+)",
    re.IGNORECASE,
)
_CURL_DATA_RE = re.compile(
    r"(?:--data-raw|--data-binary|--data|-d)\s+", re.IGNORECASE
)


def _path_variants(path: str) -> list[str]:
    """Handle gateway prefixes such as /api/base/... or /bw-api/base/..."""

    result = [path]
    stripped = _strip_api_prefix(path)
    if stripped != path:
        result.append(stripped)
    parts = [part for part in stripped.split("/") if part]
    for index in range(1, min(4, len(parts))):
        result.append("/" + "/".join(parts[index:]))
    return list(dict.fromkeys(result))


def _to_status(value: str) -> int | None:
    normalized = (
        value.replace("o", "0")
        .replace("O", "0")
        .replace("s", "5")
        .replace("S", "5")
    )
    try:
        number = int(normalized)
    except ValueError:
        return None
    return number if 400 <= number <= 599 else None


def _find_status(text: str) -> int | None:
    for pattern in (_STATUS_RE, _STATUS_LOOSE_RE):
        match = pattern.search(text)
        if match:
            status = _to_status(match.group(1))
            if status is not None:
                return status
    return None


def _strip_api_prefix(path: str) -> str:
    value = path.strip()
    for prefix in ("/bw-api", "/api"):
        if value.startswith(prefix + "/"):
            return value[len(prefix) :]
    return value


def _clean_path(raw: str) -> str:
    value = raw.strip().strip("\"'<>")
    value = value.split("?", 1)[0].split("#", 1)[0]
    value = value.rstrip(".,;:)]}")
    value = re.sub(r"([^/])/+", r"\1/", value)
    return _strip_api_prefix(value)


def extract_hints(text: str) -> dict[str, Any]:
    """Extract method / path / status / error lines from OCR text."""

    clean = redact_secrets(text)
    compact = re.sub(r"\s*/\s*", "/", clean)
    path_sources = [clean, compact]
    lines = [line.strip() for line in clean.splitlines() if line.strip()]

    method: str | None = None
    curl_mode = bool(_CURL_RE.search(clean))
    if curl_mode:
        curl_method = _CURL_METHOD_RE.search(clean)
        if curl_method and curl_method.group(1).upper() in HTTP_METHODS:
            method = curl_method.group(1).upper()
        elif _CURL_DATA_RE.search(clean):
            method = "POST"
    if method is None:
        method_match = _REQUEST_METHOD_RE.search(clean)
        if method_match and method_match.group(1).upper() in HTTP_METHODS:
            method = method_match.group(1).upper()
        else:
            methods = [item.upper() for item in _METHOD_RE.findall(compact)]
            unique_methods = list(dict.fromkeys(methods))
            if len(unique_methods) == 1:
                method = unique_methods[0]

    paths: list[str] = []
    for source in path_sources:
        for url in _URL_RE.findall(source):
            try:
                candidate = urlsplit(url).path
            except ValueError:
                candidate = ""
            if candidate and candidate != "/":
                paths.append(_clean_path(candidate))
        if curl_mode:
            continue
        for match in _PATH_RE.findall(source):
            candidate = _clean_path(match)
            if "://" in candidate or candidate.startswith("//") or ":" in candidate:
                continue
            if candidate and candidate != "/" and len(candidate) > 2:
                paths.append(candidate)
    paths = [
        item
        for item in dict.fromkeys(paths)
        if not item.lower().endswith((".png", ".jpg", ".jpeg", ".svg", ".css", ".js"))
    ][:8]

    status: int | None = None
    for line in lines:
        if "status" in line.lower() or "状态" in line:
            status = _find_status(line)
            if status:
                break
    if status is None:
        http_status = _HTTP_STATUS_RE.search(compact)
        if http_status:
            status = int(http_status.group(1))

    operation_id: str | None = None
    operation_match = _OPERATION_RE.search(clean)
    if operation_match:
        operation_id = operation_match.group(1)

    error_lines = [line for line in lines if _ERROR_HINT_RE.search(line)][:8]
    words = [
        word
        for word in dict.fromkeys(_WORD_RE.findall(clean))
        if not word.lower().startswith(("request", "response", "localhost", "http"))
    ][:8]

    return {
        "method": method,
        "paths": paths,
        "status": status,
        "operationId": operation_id,
        "errorLines": error_lines,
        "words": words,
    }


_REQUEST_URL_RE = re.compile(r"request\s*url|status\s*code|--data-raw|--data-binary", re.IGNORECASE)
_HTTP_LINE_RE = re.compile(r"\bHTTP(?:/\d(?:\.\d+)?)?\s+[45]\d{2}\b", re.IGNORECASE)
_EXCEPTION_RE = re.compile(r"\b(traceback|exception|uncaught|typeerror|referenceerror)\b", re.IGNORECASE)


def classify_ocr_text(text: str) -> dict[str, Any]:
    """Classify OCR text into API-error screenshot vs UI screenshot.

    This is intentionally heuristic and local; it only decides which Agent
    should receive the image, never whether an endpoint is correct.
    """

    clean = redact_secrets(text or "")
    hints = extract_hints(clean)
    paths = list(hints.get("paths") or [])
    endpoint_like = any(
        re.match(r"^/(?:api|bw-api)?/?[A-Za-z0-9_-]+/", path)
        for path in paths
    )
    strong_api = bool(
        hints.get("status")
        or hints.get("operationId")
        or _CURL_RE.search(clean)
        or _REQUEST_URL_RE.search(clean)
        or _HTTP_LINE_RE.search(clean)
        or _EXCEPTION_RE.search(clean)
        or (hints.get("method") and paths)
    )
    api_error = strong_api or (endpoint_like and bool(hints.get("errorLines")))
    if api_error:
        kind = "api_error"
        reason = "api_signal"
    elif clean.strip():
        kind = "ui"
        reason = "ocr_without_api_signal"
    else:
        kind = "unknown"
        reason = "empty_ocr"
    return {
        "ok": True,
        "kind": kind,
        "reason": reason,
        "text": clean[:2000],
        "hints": hints,
    }


def classify_image(path: Path) -> dict[str, Any]:
    ocr = ocr_image(path)
    result = classify_ocr_text(str(ocr.get("text") or ""))
    result["imagePath"] = str(path)
    result["ocr"] = {
        "engine": ocr.get("engine") or "",
        "lineCount": len(ocr.get("lines") or []),
    }
    return result


def resolve_project(
    settings: Settings,
    project_id: str | None = None,
    project_path: str | None = None,
    cwd: Path | None = None,
) -> dict[str, Any]:
    if project_id:
        project = settings.project_by_id(project_id)
        if project is None:
            raise ValueError("项目不存在")
        return project
    if project_path:
        target = Path(project_path).expanduser().resolve()
        for project in settings.projects:
            if Path(project["path"]).resolve() == target:
                return project
        raise ValueError(f"项目未在 AgentBoard 登记：{target}")
    current = (cwd or Path.cwd()).resolve()
    matches = [
        project
        for project in settings.projects
        if current == Path(project["path"]).resolve()
        or Path(project["path"]).resolve() in current.parents
    ]
    if matches:
        matches.sort(key=lambda item: len(item["path"]), reverse=True)
        return matches[0]
    active = settings.active_project
    if active:
        return active
    raise ValueError("未找到项目，请传 --project 或 --project-path")


def _match_endpoints(
    api_index: ApiIndexStore,
    project_id: str,
    hints: dict[str, Any],
) -> list[dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    paths = list(hints.get("paths") or [])
    method = hints.get("method")

    def collect(query: str, query_method: str | None, base_score: float) -> None:
        for with_pages in (True, False):
            result = api_index.search(
                project_id,
                query,
                method=query_method,
                limit=20,
                with_pages=with_pages,
            )
            for endpoint in result["endpoints"]:
                endpoint_path = endpoint["path"]
                if endpoint_path == query:
                    score = 1.0
                elif endpoint_path.endswith(query) or query.endswith(endpoint_path):
                    score = 0.9
                else:
                    score = 0.7
                if query_method and endpoint["method"] == query_method:
                    score += 0.1
                if endpoint.get("pages"):
                    score += 0.1
                score += base_score
                current = found.get(endpoint["id"])
                if current is None or score > current["matchScore"]:
                    found[endpoint["id"]] = {**endpoint, "matchScore": round(score, 3)}

    for path in paths:
        for variant in _path_variants(path):
            collect(variant, method, 0.0)
            if not method:
                collect(variant, None, 0.0)
            if any(item.get("pages") for item in found.values()):
                break
        if any(item.get("pages") for item in found.values()):
            break

    if not found and not paths and hints.get("operationId"):
        collect(str(hints["operationId"]), None, -0.1)
    if not found and not paths:
        for word in hints.get("words", [])[:4]:
            collect(word, None, -0.3)
            if found:
                break

    unique: dict[tuple[str, str], dict[str, Any]] = {}
    for item in found.values():
        key = (item["method"], item["path"])
        current = unique.get(key)
        if current is None or item["matchScore"] > current["matchScore"]:
            unique[key] = item
    ordered = sorted(
        unique.values(),
        key=lambda item: (-item["matchScore"], not bool(item.get("pages"))),
    )
    if ordered:
        best = ordered[0]["matchScore"]
        if best >= 0.9:
            ordered = [item for item in ordered if item["matchScore"] >= best - 0.05]
        else:
            ordered = ordered[:3]
    return ordered[:8]


def _similar(
    knowledge: KnowledgeStore,
    project_id: str,
    hints: dict[str, Any],
    endpoints: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    queries: list[str] = []
    for error_line in hints.get("errorLines", [])[:2]:
        queries.append(error_line[:120])
    for endpoint in endpoints[:2]:
        queries.append(endpoint["path"])
    queries.extend(hints.get("paths", [])[:1])

    hits: list[dict[str, Any]] = []
    seen: set[str] = set()

    def collect_hits(scope: str | None) -> None:
        for query in queries:
            if not query:
                continue
            result = knowledge.search(
                query,
                project_id=scope,
                source_type="test_run",
                status="failed",
                limit=6,
            )
            for hit in result["hits"]:
                citation = str(hit.get("citation") or hit.get("documentId"))
                if citation in seen:
                    continue
                seen.add(citation)
                hits.append(hit)
            if len(hits) >= 8:
                return

    collect_hits(project_id)
    if not hits and project_id:
        collect_hits(None)

    error_queries = []
    for path in hints.get("paths", [])[:2]:
        error_queries.append(path)
    for error_line in hints.get("errorLines", [])[:2]:
        error_queries.append(error_line[:80])
    errors: list[dict[str, Any]] = []
    error_seen: set[str] = set()

    def collect_errors(scope: str | None) -> None:
        for query in error_queries:
            for item in knowledge.list_errors(
                project_id=scope, keyword=query, limit=10
            ):
                key = str(item["signature"])
                if key in error_seen:
                    continue
                error_seen.add(key)
                errors.append(item)
            if len(errors) >= 10:
                return

    collect_errors(project_id)
    if not errors and project_id:
        collect_errors(None)
    return hits[:8], errors[:10]


def _status_hint(status: int | None) -> str | None:
    if status is None:
        return None
    if status >= 500:
        return f"接口返回 {status}，优先检查后端异常、网关和请求参数；打开接口响应体确认堆栈。"
    if status in {401, 403}:
        return f"接口返回 {status}，优先检查登录态、token 过期、租户 / 权限配置。"
    if status == 404:
        return "接口返回 404，检查路径、环境域名和 /api 或 /bw-api 代理前缀是否一致。"
    if status in {400, 409, 422}:
        return f"接口返回 {status}，检查页面表单参数、必填项和请求体字段。"
    return f"接口返回 {status}，结合响应体和页面操作步骤定位。"


def _build_diagnosis(
    hints: dict[str, Any],
    endpoints: list[dict[str, Any]],
    similar: list[dict[str, Any]],
    errors: list[dict[str, Any]],
) -> dict[str, Any]:
    tips: list[str] = []
    citations: list[str] = []
    if not endpoints:
        tips.append(
            "没有从截图中识别到明确接口。请截取包含 Request URL / Request Method 的网络面板，"
            "或直接粘贴接口路径 / operationId。"
        )
    for endpoint in endpoints[:4]:
        pages = endpoint.get("pages") or []
        if pages:
            page_text = "；".join(
                f"{page.get('routePath') or '全局组件'} → {page.get('pageFile')}"
                for page in pages[:3]
            )
            tips.append(f"接口 {endpoint['method']} {endpoint['path']} 对应页面：{page_text}")
            for page in pages[:3]:
                if page.get("routePath"):
                    citations.append(f"{page['routePath']} ({page['pageFile']})")
        else:
            tips.append(
                f"接口 {endpoint['method']} {endpoint['path']} 暂未找到调用页面；"
                "请检查 API 扫描目录，或直接在源码中搜索该路径。"
            )
    status_tip = _status_hint(hints.get("status"))
    if status_tip:
        tips.append(status_tip)

    known = [
        item
        for item in errors
        if item.get("rootCause") or item.get("fix") or item.get("status") == "fixed"
    ]
    for item in known[:3]:
        detail = []
        if item.get("rootCause"):
            detail.append(f"根因：{item['rootCause']}")
        if item.get("fix"):
            detail.append(f"修复：{item['fix']}")
        if detail:
            tips.append(f"历史经验（{item['kind']}）：" + "；".join(detail))
            citations.append(f"error:{item['signature']}")

    for item in similar[:3]:
        tips.append(f"相似失败：{item.get('title')}（{item.get('citation')}）")
        if item.get("citation"):
            citations.append(str(item["citation"]))

    summary = "未识别到明确接口"
    if endpoints:
        best = endpoints[0]
        summary = f"{best['method']} {best['path']}"
        if hints.get("status"):
            summary += f"（HTTP {hints['status']}）"
        if best.get("pages"):
            summary += f" → {best['pages'][0].get('routePath') or best['pages'][0].get('pageFile')}"
        else:
            summary += "（未关联页面）"

    return {"summary": summary, "tips": tips, "citations": list(dict.fromkeys(citations))}


def _render_markdown(result: dict[str, Any]) -> str:
    diagnosis = result["diagnosis"]
    lines = [
        "# 截图接口排查",
        "",
        f"**识别结果**：{diagnosis['summary']}",
        "",
        "## OCR 文本",
        "```text",
        redact_secrets(result["ocr"].get("text", ""))[:3000],
        "```",
        "",
        "## 对应页面",
    ]
    endpoints = result.get("endpoints", [])
    if not endpoints:
        lines.append("- 未匹配到接口")
    for endpoint in endpoints[:5]:
        lines.append(f"- `{endpoint['method']} {endpoint['path']}`")
        for page in (endpoint.get("pages") or [])[:5]:
            lines.append(
                f"  - {page.get('routePath') or '全局组件'} — `{page.get('pageFile')}`"
            )

    lines.extend(["", "## 相似失败"])
    if not result.get("similar"):
        lines.append("- 没有检索到相似执行记录")
    for item in result.get("similar", [])[:5]:
        lines.append(f"- {item.get('title')} — `{item.get('citation')}`")
        if item.get("snippet"):
            lines.append(f"  - {item['snippet'][:240]}")

    lines.extend(["", "## 已知错误签名 / 修复"])
    if not result.get("errors"):
        lines.append("- 没有检索到错误签名")
    for item in result.get("errors", [])[:5]:
        lines.append(
            f"- [{item.get('kind')}/{item.get('level')}] {item.get('text')}"
            f"（{item.get('occurrences')} 次）"
        )
        if item.get("rootCause"):
            lines.append(f"  - 根因：{item['rootCause']}")
        if item.get("fix"):
            lines.append(f"  - 修复：{item['fix']}")

    lines.extend(["", "## 排查建议"])
    for tip in diagnosis.get("tips", []):
        lines.append(f"- {tip}")

    lines.extend(["", "## 引用"])
    if not diagnosis.get("citations"):
        lines.append("- 无")
    for citation in diagnosis.get("citations", []):
        lines.append(f"- `{citation}`")
    return "\n".join(lines)


def diagnose_text(
    text: str,
    project_id: str,
    settings: Settings,
    knowledge: KnowledgeStore,
    api_index: ApiIndexStore,
    *,
    image_path: str = "",
    engine: str = "text",
) -> dict[str, Any]:
    hints = extract_hints(text)
    endpoints = _match_endpoints(api_index, project_id, hints)
    similar, errors = _similar(knowledge, project_id, hints, endpoints)
    diagnosis = _build_diagnosis(hints, endpoints, similar, errors)
    result = {
        "ok": True,
        "imagePath": image_path,
        "ocr": {
            "engine": engine,
            "text": redact_secrets(text),
            "lines": [{"text": line} for line in text.splitlines() if line.strip()],
        },
        "hints": hints,
        "endpoints": endpoints,
        "similar": similar,
        "errors": errors,
        "diagnosis": diagnosis,
    }
    result["markdown"] = _render_markdown(result)
    return result


def diagnose_image(
    path: Path,
    project_id: str,
    settings: Settings,
    knowledge: KnowledgeStore,
    api_index: ApiIndexStore,
) -> dict[str, Any]:
    ocr = ocr_image(path)
    result = diagnose_text(
        ocr.get("text", ""),
        project_id,
        settings,
        knowledge,
        api_index,
        image_path=str(path),
        engine=str(ocr.get("engine") or "ocr"),
    )
    result["ocr"] = ocr
    result["markdown"] = _render_markdown(result)
    return result