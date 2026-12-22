"""Agent Profile sidecars, route generation and preflight validation.

Agent Profile is AgentBoard-owned metadata. It is deliberately stored in a
sidecar JSON next to the Agent Markdown instead of OpenCode frontmatter, so
``opencode debug agents`` never sees unknown fields.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from agentboard.services.text_read import read_json_object

log = logging.getLogger(__name__)

PROFILE_SUFFIX = ".agentboard.json"
DEFAULT_AGENT_VERSION = "1.0.0"
MAX_PROMPT_CHARS = 20_000
ROUTE_LOG_FILENAME = "agent-routes.jsonl"
ROUTE_FIXTURE_FILENAME = "agent-routes.fixtures.json"

DEFAULT_ROUTE_FIXTURES: tuple[tuple[str, str], ...] = (
    # bw-ui：专用绘图 / UI 修改
    ("修改UI", "bw-ui"),
    ("绘制UI", "bw-ui"),
    ("根据导入的UI图和需求文档画页面", "bw-ui"),
    ("按这个设计稿还原页面", "bw-ui"),
    ("按这个截图实现页面，用 mock 数据", "bw-ui"),
    # bw-api：根据 swagger 接口改业务逻辑 / 接口封装
    ("swagger 生成 api 文件", "bw-api"),
    ("根据 swagger 接口改业务逻辑", "bw-api"),
    ("按接口文档更新接口封装", "bw-api"),
    ("用 openapi 生成接口", "bw-api"),
    # api-doctor：专用排查接口报错
    ("接口报错 500", "api-doctor"),
    ("页面报错，截图如下", "api-doctor"),
    ("OCR 截图", "api-doctor"),
    ("curl https://example.com/api/users", "api-doctor"),
    ("Request URL: /api/users", "api-doctor"),
    ("Status Code: 500", "api-doctor"),
    ("UI图实现页面，接口报错", "api-doctor"),
    ("菜单接口报错", "api-doctor"),
    ("按 UI 图实现页面并修复接口报错 500", "api-doctor"),
    # bw-bug-list：专用调 bugList 批量修改缺陷
    ("帮我处理 bug list 里待修复的缺陷", "bw-bug-list"),
    ("按 bug 清单批量修改", "bw-bug-list"),
    ("查询缺陷列表", "bw-bug-list"),
    ("修复待修复 bug", "bw-bug-list"),
    # 不路由
    ("整理一下需求文档", "no-route"),
    ("左侧菜单无法点击收起", "no-route"),
    ("按钮点击没反应", "no-route"),
    ("页面样式错乱", "no-route"),
    ("弹窗遮挡了按钮", "no-route"),
    ("首页白屏", "no-route"),
)

CAPABILITY_RANK = {
    "api": 10,
    "ui": 20,
    "debug": 30,
    "test": 40,
    "review": 50,
    "i18n": 60,
    "release": 70,
}
KNOWN_CAPABILITIES = tuple(CAPABILITY_RANK)

API_ERROR_PATTERN = (
    r"(报错|错误|异常|失败|超时|状态码|\b(?:4\d\d|5\d\d)\b|request\s+url|"
    r"status\s+code|curl|--data-raw|接口[^\n]{0,20}(?:报错|失败|异常|超时))"
)

ROUTE_SAMPLES = (
    "swagger 生成 api 文件",
    "按 UI 图实现页面",
    "接口报错 500",
    "菜单无法点击收起",
    "整理一下需求文档",
)

SENSITIVE_PATTERNS = (
    ("私钥", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    ("AWS Access Key", r"\bAKIA[0-9A-Z]{16}\b"),
    ("API Key", r"\bsk-[A-Za-z0-9]{20,}\b"),
    ("Bearer Token", r"(?i)\bBearer\s+[A-Za-z0-9._\-]{20,}\b"),
    (
        "疑似密钥赋值",
        (
            r"(?i)\b(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?token)"
            r"\b\s*[:=]\s*['\"]?"
            r"(?!(?:string|number|boolean|unknown|any|null|undefined|never|void)\b)"
            r"[^\s'\"]{6,}"
        ),
    ),
)


def profile_path(agent_path: Path) -> Path:
    name = agent_path.name.removesuffix(".md")
    return agent_path.with_name(name + PROFILE_SUFFIX)


def _clean_list(value: Any, *, limit: int = 50, item_limit: int = 500) -> list[str]:
    if isinstance(value, str):
        items: Iterable[Any] = value.splitlines()
    elif isinstance(value, (list, tuple)):
        items = value
    else:
        items = []
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in items:
        text = str(item or "").strip()[:item_limit]
        if not text or text in seen:
            continue
        seen.add(text)
        cleaned.append(text)
        if len(cleaned) >= limit:
            break
    return cleaned


def _clean_text(value: Any, *, limit: int) -> str:
    return str(value or "").strip()[:limit]


def default_profile() -> dict[str, Any]:
    return {
        "capabilities": [],
        "triggers": [],
        "allowPaths": [],
        "denyPaths": [],
        "owner": "",
        "version": DEFAULT_AGENT_VERSION,
        "routePriority": 0,
    }


def _clean_int(value: Any, *, default: int = 0, minimum: int = -1000, maximum: int = 1000) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, number))


def normalize_profile(raw: Any) -> dict[str, Any]:
    data = raw if isinstance(raw, dict) else {}
    capabilities = [
        item.lower()
        for item in _clean_list(data.get("capabilities"), limit=20, item_limit=40)
    ]
    return {
        "capabilities": capabilities,
        "triggers": _clean_list(data.get("triggers"), limit=50, item_limit=1000),
        "allowPaths": _clean_list(data.get("allowPaths"), limit=50, item_limit=500),
        "denyPaths": _clean_list(data.get("denyPaths"), limit=50, item_limit=500),
        "owner": _clean_text(data.get("owner"), limit=120),
        "version": _clean_text(data.get("version"), limit=40) or DEFAULT_AGENT_VERSION,
        "routePriority": _clean_int(data.get("routePriority"), default=0),
    }


def read_profile(agent_path: Path) -> dict[str, Any]:
    path = profile_path(agent_path)
    if not path.is_file():
        return default_profile()
    data = read_json_object(path)
    if data is None:
        log.warning("agent profile is unreadable, falling back to defaults: %s", path)
        return default_profile()
    return normalize_profile(data)


def write_profile(agent_path: Path, profile: Any) -> Path:
    target = profile_path(agent_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(
        json.dumps(normalize_profile(profile), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    os.replace(tmp, target)
    return target


def delete_profile(agent_path: Path) -> None:
    profile_path(agent_path).unlink(missing_ok=True)


def capability_rank(profile: dict[str, Any]) -> int:
    ranks = [
        CAPABILITY_RANK[item]
        for item in profile.get("capabilities") or []
        if item in CAPABILITY_RANK
    ]
    return min(ranks) if ranks else 99


def trigger_pattern(profile: dict[str, Any]) -> str:
    triggers = [item for item in profile.get("triggers") or [] if str(item).strip()]
    if not triggers:
        return ""
    return "|".join(f"(?:{item})" for item in triggers)


def _search(pattern: str, text: str) -> bool:
    if not pattern:
        return False
    try:
        # Match JavaScript RegExp semantics: \b/\w/\d/\s are ASCII-based in JS.
        # Without re.ASCII, Python treats CJK as word chars and "报500" would
        # not match \b500\b here even though the Node plugin routes it.
        return re.search(pattern, text, re.IGNORECASE | re.ASCII) is not None
    except re.error:
        return False


def route_matches(profile: dict[str, Any], text: str) -> bool:
    return _search(trigger_pattern(profile), text)


def route_blocked(profile: dict[str, Any], text: str) -> bool:
    if "ui" not in (profile.get("capabilities") or []):
        return False
    return _search(API_ERROR_PATTERN, text)


def route_agents(agents: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deduplicate by id, keeping the first (active project) entry."""
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in agents:
        agent_id = str(item.get("id") or "")
        if not agent_id or agent_id in seen:
            continue
        seen.add(agent_id)
        profile = normalize_profile(item.get("profile"))
        result.append(
            {
                "id": agent_id,
                "label": str(item.get("description") or agent_id),
                "scope": item.get("scope"),
                "projectId": item.get("projectId"),
                "mode": item.get("mode") or "primary",
                "profile": profile,
            }
        )
    return result


def build_route_table(agents: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    routes: list[dict[str, Any]] = []
    for item in route_agents(agents):
        if item.get("mode") == "subagent":
            continue
        profile = item["profile"]
        pattern = trigger_pattern(profile)
        if not pattern:
            continue
        route = {
            "agent": item["id"],
            "label": item["label"],
            "match": pattern,
            "flags": "i",
        }
        if "ui" in (profile.get("capabilities") or []):
            route["blockedBy"] = API_ERROR_PATTERN
        routes.append(
            {
                **route,
                "_priority": int(profile.get("routePriority") or 0),
                "_rank": capability_rank(profile),
            }
        )
    routes.sort(
        key=lambda item: (
            -item["_priority"],
            item["_rank"],
            str(item["agent"]).lower(),
        )
    )
    for route in routes:
        route.pop("_priority", None)
        route.pop("_rank", None)
    return routes


def write_route_table(home: Path, routes: list[dict[str, Any]]) -> Path:
    target = home / "agent-routes.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(
        json.dumps(routes, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    os.replace(tmp, target)
    return target


def route_fixtures_path(home: Path) -> Path:
    return home / ROUTE_FIXTURE_FILENAME


def default_route_fixtures() -> list[dict[str, str]]:
    return [{"text": text, "expected": expected} for text, expected in DEFAULT_ROUTE_FIXTURES]


def normalize_route_fixtures(raw: Any) -> list[dict[str, str]]:
    items = raw.get("fixtures") if isinstance(raw, dict) else raw
    if not isinstance(items, (list, tuple)):
        return []
    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in items:
        if isinstance(item, dict):
            text = str(item.get("text") or "").strip()[:5000]
            expected = str(item.get("expected") or "").strip()[:200] or "no-route"
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            text = str(item[0] or "").strip()[:5000]
            expected = str(item[1] or "").strip()[:200] or "no-route"
        else:
            continue
        if not text or text in seen:
            continue
        seen.add(text)
        result.append({"text": text, "expected": expected})
        if len(result) >= 500:
            break
    return result


def write_route_fixtures(home: Path, fixtures: Any) -> Path:
    normalized = normalize_route_fixtures(fixtures)
    if not normalized:
        raise ValueError("路由评测样例不能为空，格式为 [{text, expected}]")
    target = route_fixtures_path(home)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(
        json.dumps(normalized, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    os.replace(tmp, target)
    return target


def read_route_fixtures(home: Path) -> tuple[list[dict[str, str]], str, str]:
    target = route_fixtures_path(home)
    if target.is_file():
        try:
            data = json.loads(target.read_text(encoding="utf-8"))
            fixtures = normalize_route_fixtures(data)
            if fixtures:
                return fixtures, "file", str(target)
        except (OSError, json.JSONDecodeError):
            log.warning("route fixtures unreadable: %s", target)
    return default_route_fixtures(), "default", str(target)


def ensure_route_fixtures(home: Path) -> Path:
    target = route_fixtures_path(home)
    if not target.is_file():
        write_route_fixtures(home, default_route_fixtures())
    return target


def evaluate_route_table(
    fixtures: Iterable[dict[str, Any]],
    routes: Iterable[dict[str, Any]],
    available_ids: set[str] | None = None,
) -> dict[str, Any]:
    compiled: list[dict[str, Any]] = []
    for config in routes:
        if not isinstance(config, dict):
            continue
        agent = str(config.get("agent") or "")
        match_text = str(config.get("match") or "")
        if not agent or not match_text:
            continue
        flag_text = str(config.get("flags") or "i").lower()
        # re.ASCII aligns Python's \b / \w / \d / \s with JavaScript RegExp.
        flags = re.ASCII
        if "i" in flag_text:
            flags |= re.IGNORECASE
        if "m" in flag_text:
            flags |= re.MULTILINE
        if "s" in flag_text:
            flags |= re.DOTALL
        try:
            match = re.compile(match_text, flags)
            blocked = (
                re.compile(str(config["blockedBy"]), flags)
                if config.get("blockedBy")
                else None
            )
        except re.error:
            continue
        compiled.append({"agent": agent, "match": match, "blocked": blocked})

    cases: list[dict[str, Any]] = []
    passed = 0
    for fixture in fixtures:
        text = str(fixture.get("text") or "")
        expected = str(fixture.get("expected") or "no-route")
        actual = "no-route"
        reason = "no-route"
        for route in compiled:
            if not route["match"].search(text):
                continue
            if route["blocked"] and route["blocked"].search(text):
                continue
            if available_ids is not None and route["agent"] not in available_ids:
                actual = "no-route"
                reason = f"{route['agent']} unavailable"
            else:
                actual = route["agent"]
                reason = "matched"
            break
        ok = actual == expected
        if ok:
            passed += 1
        cases.append(
            {
                "text": text,
                "expected": expected,
                "actual": actual,
                "passed": ok,
                "reason": reason,
            }
        )
    total = len(cases)
    return {
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "accuracy": round(passed / total, 4) if total else 0.0,
        "cases": cases,
    }


def detect_route_conflicts(
    agents: Iterable[dict[str, Any]],
    samples: Iterable[str] = ROUTE_SAMPLES,
) -> list[dict[str, Any]]:
    items = route_agents(agents)
    conflicts: list[dict[str, Any]] = []
    for sample in samples:
        matched = [
            item["id"]
            for item in items
            if item.get("mode") != "subagent"
            and route_matches(item["profile"], sample)
            and not route_blocked(item["profile"], sample)
        ]
        if len(matched) > 1:
            conflicts.append({"prompt": sample, "agents": matched})
    return conflicts


def validate_profile(
    agent_id: str,
    profile: Any,
    other_agents: Iterable[dict[str, Any]] = (),
) -> list[str]:
    data = normalize_profile(profile)
    warnings: list[str] = []
    capabilities = data["capabilities"]
    triggers = data["triggers"]

    if not capabilities:
        warnings.append("未配置 capabilities，路由和筛选无法判断这个 Agent 的职责")
    unknown = [item for item in capabilities if item not in KNOWN_CAPABILITIES]
    if unknown:
        warnings.append(f"capabilities 含未命名能力：{', '.join(unknown)}")
    if not triggers:
        warnings.append("未配置 triggers，这个 Agent 不会进入 agent-routes.json")

    invalid = []
    for trigger in triggers:
        try:
            re.compile(trigger, re.ASCII)
        except re.error as exc:
            invalid.append(f"{trigger}: {exc}")
    if invalid:
        warnings.append(f"trigger 正则非法：{'; '.join(invalid[:3])}")

    if not data["allowPaths"] and any(
        item in {"ui", "api", "test", "review"} for item in capabilities
    ):
        warnings.append("未配置 allowPaths，权限边界仍只能靠 prompt 约束")
    if not data["owner"]:
        warnings.append("未填写 owner，后续变更追踪会缺少负责人")
    if not data["version"]:
        warnings.append("未填写 version，无法区分 Agent 版本")

    current = {
        "id": agent_id,
        "description": "",
        "profile": data,
    }
    conflicts = detect_route_conflicts([*other_agents, current])
    for conflict in conflicts:
        if agent_id in conflict["agents"]:
            warnings.append(
                f"路由冲突：样例「{conflict['prompt']}」同时命中 "
                f"{' / '.join(conflict['agents'])}"
            )
    return warnings


def prompt_warnings(text: str) -> list[str]:
    warnings: list[str] = []
    if len(text) > MAX_PROMPT_CHARS:
        warnings.append(
            f"System Prompt 过长（{len(text)} 字符），建议拆分或精简，"
            "避免占用过多上下文"
        )
    findings = scan_sensitive(text)
    if findings:
        warnings.append(
            f"检测到疑似敏感信息（{'、'.join(findings)}），请确认不要写入 Agent 正文"
        )
    return warnings


def scan_sensitive(text: str) -> list[str]:
    findings: list[str] = []
    for label, pattern in SENSITIVE_PATTERNS:
        try:
            if re.search(pattern, text):
                findings.append(label)
        except re.error:
            continue
    return findings


def route_log_path(home: Path) -> Path:
    return home / "logs" / ROUTE_LOG_FILENAME


ROUTE_LOG_UNREADABLE = (
    "无法读取路由日志，文件可能被 DLP / 安全软件拦截或编码异常。"
    "请把 AgentBoard.exe 加入白名单，或改用源码模式启动（scripts\\client.ps1 / dev.ps1）。"
)


def _decode_utf8(raw: bytes) -> str | None:
    for encoding in ("utf-8-sig", "utf-8"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return None


def _read_route_bytes_via_type(path: Path) -> bytes:
    """Fallback for DLP-blocked packaged clients on Windows.

    The unsigned frozen exe can receive an encrypted stream for text files while
    the signed system ``type`` command still reads the real bytes.
    """
    if os.name != "nt":
        return b""
    try:
        proc = subprocess.run(
            ["cmd", "/c", "type", str(path)],
            capture_output=True,
            timeout=5,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return b""
    return proc.stdout if proc.returncode == 0 else b""


def _parse_route_lines(text: str, limit: int) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for line in text.splitlines()[-max(1, limit) :]:
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            items.append(item)
    items.reverse()
    return items


def read_route_log_with_warning(
    home: Path, limit: int = 50
) -> tuple[list[dict[str, Any]], str | None]:
    path = route_log_path(home)
    if not path.is_file():
        return [], None
    try:
        raw = path.read_bytes()
    except OSError:
        return [], None

    text = _decode_utf8(raw) if raw else ""
    if text is None:
        text = _decode_utf8(_read_route_bytes_via_type(path))
    if text is None:
        # Last resort for a genuinely GBK-encoded file; encrypted DLP streams
        # will usually fail to parse and fall through to the warning below.
        try:
            text = raw.decode("gb18030")
        except UnicodeDecodeError:
            text = None

    if text is None:
        log.warning("route log is not decodable: %s", path)
        return [], ROUTE_LOG_UNREADABLE

    items = _parse_route_lines(text, limit)
    if raw.strip() and not items:
        log.warning("route log has no valid JSON lines: %s", path)
        return [], ROUTE_LOG_UNREADABLE
    return items, None


def read_route_log(home: Path, limit: int = 50) -> list[dict[str, Any]]:
    items, _ = read_route_log_with_warning(home, limit)
    return items


def permission_boundary_errors(
    permissions: Iterable[dict[str, Any]] | None,
) -> list[str]:
    """Hard boundaries that must block saving an Agent definition.

    Warnings are still shown in preview; these rules are intentionally blocking
    because a wildcard allow on shell or edit/write gives an Agent unbounded
    side effects regardless of what the prompt says.
    """

    broad_resources = {"*", "**", "/**", "**/*"}
    errors: list[str] = []
    seen: set[tuple[str, str]] = set()
    for rule in permissions or []:
        if not isinstance(rule, dict):
            continue
        action = str(rule.get("action") or "")
        resource = str(rule.get("resource") or "*")
        effect = str(rule.get("effect") or "allow")
        if effect != "allow" or resource not in broad_resources:
            continue
        if action in {"*", "shell", "edit", "write", "subtask"}:
            key = (action, resource)
            if key in seen:
                continue
            seen.add(key)
            if action == "*":
                errors.append(
                    "高风险权限：禁止 action=* / effect=allow 全权限规则；请按能力逐项声明权限"
                )
            elif action == "shell":
                errors.append(
                    "高风险权限：禁止 shell allow *；请改为 ask，或按允许命令模式收敛 resource"
                )
            else:
                errors.append(
                    f"高风险权限：禁止 {action} allow {resource}；请改为 ask，"
                    "或用 allowPaths/denyPaths 对应的路径模式收敛 resource"
                )
    return errors


def route_preview(
    text: str,
    agents: Iterable[dict[str, Any]],
    available_ids: set[str] | None = None,
) -> dict[str, Any]:
    candidates: list[dict[str, Any]] = []
    for item in route_agents(agents):
        profile = item["profile"]
        pattern = trigger_pattern(profile)
        if item.get("mode") == "subagent":
            matched = False
            blocked = False
            available = False
            reason = "subagent 不参与自动路由"
        else:
            matched = route_matches(profile, text) if pattern else False
            blocked = route_blocked(profile, text) if pattern else False
            available = True if available_ids is None else item["id"] in available_ids
            if not pattern:
                reason = "未配置 triggers"
            elif blocked:
                reason = "命中 UI 规则，但存在接口错误信号，优先 api-doctor"
            elif matched:
                reason = "命中 triggers"
            else:
                reason = "未命中"
        candidates.append(
            {
                "agent": item["id"],
                "label": item["label"],
                "capabilities": profile["capabilities"],
                "routePriority": int(profile.get("routePriority") or 0),
                "mode": item.get("mode") or "primary",
                "matched": matched,
                "blocked": blocked,
                "available": available,
                "reason": reason,
            }
        )
    candidates.sort(
        key=lambda item: (
            -int(item.get("routePriority") or 0),
            capability_rank({"capabilities": item["capabilities"]}),
            str(item["agent"]).lower(),
        )
    )
    matched_candidates = [
        item
        for item in candidates
        if item["matched"] and not item["blocked"] and item["available"]
    ]
    matched = matched_candidates[0] if matched_candidates else None
    conflicts = []
    if len(matched_candidates) > 1:
        conflicts.append(
            {
                "prompt": text,
                "agents": [item["agent"] for item in matched_candidates],
            }
        )
    return {
        "query": text,
        "matched": matched,
        "candidates": candidates,
        "conflicts": conflicts,
    }