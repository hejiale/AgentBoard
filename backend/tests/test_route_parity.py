from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from agentboard.services.agent_profiles import (
    API_ERROR_PATTERN,
    evaluate_route_table,
    route_preview,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNTIME_PATH = REPO_ROOT / "integrations" / "opencode-shared" / "runtime.mjs"

API_TRIGGER = (
    r"(报错|错误|异常|失败|超时|状态码|\b(?:4\d\d|5\d\d)\b|curl)"
)
UI_TRIGGER = r"UI\s*图|页面"


def _routes() -> list[dict[str, str]]:
    return [
        {
            "agent": "bw-ui",
            "label": "ui",
            "match": UI_TRIGGER,
            "flags": "i",
            "blockedBy": API_ERROR_PATTERN,
        },
        {
            "agent": "api-doctor",
            "label": "api",
            "match": API_TRIGGER,
            "flags": "i",
        },
    ]


def _cases() -> list[dict[str, str]]:
    return [
        {"text": "报500", "expected": "api-doctor"},
        {"text": "报 500", "expected": "api-doctor"},
        {"text": "接口报错500", "expected": "api-doctor"},
        {"text": "UI图实现页面，接口报错500", "expected": "api-doctor"},
        {"text": "按 UI 图实现页面", "expected": "bw-ui"},
        {"text": "整理需求文档", "expected": "no-route"},
        {"text": "菜单500", "expected": "api-doctor"},
        {"text": "报500 页面 UI图", "expected": "api-doctor"},
    ]


def test_route_evaluation_matches_node_runtime() -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node is required to verify JS route parity")
    assert RUNTIME_PATH.is_file()

    payload = {"routes": _routes(), "cases": _cases()}
    script = (
        f"import {{ compileRoutes, evaluateRouteTable }} from {json.dumps(RUNTIME_PATH.as_uri())};"
        "import { readFileSync } from 'node:fs';"
        "const payload = JSON.parse(readFileSync(0, 'utf8'));"
        "process.stdout.write(JSON.stringify("
        "evaluateRouteTable(compileRoutes(payload.routes), payload.cases)));"
    )
    completed = subprocess.run(
        [node, "--input-type=module", "-e", script],
        input=json.dumps(payload, ensure_ascii=False),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    js_results = json.loads(completed.stdout)
    py_results = evaluate_route_table(_cases(), _routes())["cases"]

    assert [item["actual"] for item in py_results] == [
        item["actual"] for item in js_results
    ]
    assert [item["passed"] for item in py_results] == [
        item["passed"] for item in js_results
    ]
    assert all(item["passed"] for item in js_results)


def test_route_preview_matches_js_boundary_semantics() -> None:
    agents = [
        {
            "id": "bw-ui",
            "description": "ui",
            "profile": {
                "capabilities": ["ui"],
                "triggers": [UI_TRIGGER],
                "allowPaths": ["src/pages/**"],
                "denyPaths": [],
                "owner": "tester",
                "version": "1.0.0",
                "routePriority": 0,
            },
        },
        {
            "id": "api-doctor",
            "description": "api",
            "profile": {
                "capabilities": ["debug"],
                "triggers": [API_TRIGGER],
                "allowPaths": [],
                "denyPaths": [],
                "owner": "tester",
                "version": "1.0.0",
                "routePriority": 0,
            },
        },
    ]

    assert route_preview("报500", agents)["matched"]["agent"] == "api-doctor"
    assert route_preview("报500 页面", agents)["matched"]["agent"] == "api-doctor"
