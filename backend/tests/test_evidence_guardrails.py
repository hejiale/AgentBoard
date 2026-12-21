from __future__ import annotations

import json
import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from agentboard.app import create_app
from agentboard.config import Settings
from agentboard.services.agent_profiles import (
    evaluate_route_table,
    read_route_fixtures,
    write_route_fixtures,
)
from agentboard.services.api_diagnose import classify_ocr_text
from agentboard.services.checks import CheckService, parse_check_failures


def test_parse_check_failures_handles_eslint_and_tsc():
    stdout = (
        "D:\\bw-web\\apps\\demo\\src\\a.tsx\n"
        "  10:5  error  禁止使用 React.FC  @typescript-eslint/no-unused-vars\n"
        "  12:1  error  缺少分号  @stylistic/semi\n"
        "D:\\bw-web\\src\\b.ts(3,2): error TS2322: Type 'x' is not assignable\n"
    )

    failures = parse_check_failures(stdout, "", 1)

    assert failures[0]["file"].endswith("a.tsx")
    assert failures[0]["line"] == 10
    assert failures[0]["column"] == 5
    assert failures[0]["rule"] == "@typescript-eslint/no-unused-vars"
    assert any(
        item["file"].endswith("b.ts") and item["rule"] == "typescript"
        for item in failures
    )


def test_check_service_persists_structured_run(tmp_path: Path, monkeypatch) -> None:
    project = tmp_path / "demo"
    project.mkdir()
    (project / "package.json").write_text(
        json.dumps({"scripts": {"lint": "eslint src"}}), encoding="utf-8"
    )
    (project / "pnpm-lock.yaml").write_text("", encoding="utf-8")
    settings = Settings(home=tmp_path / "home")
    settings.add_project(str(project), "demo")
    service = CheckService(settings)
    monkeypatch.setattr("agentboard.services.checks.shutil.which", lambda _name: "pnpm")
    fake = subprocess.CompletedProcess(
        ["pnpm", "run", "lint"],
        1,
        "D:\\demo\\src\\a.tsx\n  10:5  error  bad thing  @typescript-eslint/no-unused-vars\n",
        "",
    )
    monkeypatch.setattr(
        "agentboard.services.checks.subprocess.run", lambda *args, **kwargs: fake
    )

    result = service.run("lint")

    assert result["ok"] is False
    assert result["checkRunId"].startswith("chk-")
    assert result["failureCount"] == 1
    assert result["failures"][0]["rule"] == "@typescript-eslint/no-unused-vars"
    runs = service.list_runs()
    assert len(runs) == 1
    assert runs[0]["id"] == result["id"]
    full = service.get_run(result["id"])
    assert full is not None
    assert "D:\\demo\\src\\a.tsx" in full["stdout"]


def test_check_service_applies_global_guard_overlay(tmp_path: Path, monkeypatch) -> None:
    project = tmp_path / "demo"
    (project / "apps" / "demo" / "src").mkdir(parents=True)
    (project / "apps" / "demo" / "eslint.config.cjs").write_text(
        "module.exports = require('@bw-web/eslint-config');\n",
        encoding="utf-8",
    )
    eslint_entry = project / "node_modules" / "eslint" / "bin" / "eslint.js"
    eslint_entry.parent.mkdir(parents=True)
    eslint_entry.write_text("// stub\n", encoding="utf-8")
    (project / "package.json").write_text(
        json.dumps({"scripts": {"lint": "eslint src"}}), encoding="utf-8"
    )
    (project / "pnpm-lock.yaml").write_text("", encoding="utf-8")
    settings = Settings(home=tmp_path / "home")
    settings.update({"opencodeConfigDir": str(tmp_path / "opencode-config")})
    settings.add_project(str(project), "demo")
    service = CheckService(settings)

    calls: list[list[str]] = []
    guard_stdout = (
        "src/a.tsx\n"
        "  10:5  error  [API-01] 禁止使用 Pick / Required / Omit 组合类型  no-restricted-syntax\n"
    )

    def fake_run(cmd, *args, **kwargs):
        calls.append(list(cmd))
        if len(calls) == 1:
            return subprocess.CompletedProcess(cmd, 0, "lint ok", "")
        if kwargs.get("env", {}).get("AGENTBOARD_BASE_ESLINT_CONFIG") is None:
            return subprocess.CompletedProcess(cmd, 0, "lint ok", "")
        return subprocess.CompletedProcess(cmd, 1, guard_stdout, "")

    monkeypatch.setattr(
        "agentboard.services.checks.shutil.which",
        lambda name: "node" if name == "node" else "pnpm",
    )
    monkeypatch.setattr(
        "agentboard.services.checks.subprocess.run", fake_run
    )

    result = service.run("lint")

    assert result["ok"] is False
    assert any(
        item["rule"] == "no-restricted-syntax"
        and "[API-01]" in item["message"]
        and item["file"].endswith("a.tsx")
        for item in result["failures"]
    )
    guard_cmd = calls[-1]
    assert "--config" in guard_cmd
    assert str(tmp_path / "opencode-config" / "guardrails" / "overlay.config.cjs") in guard_cmd


def test_evidence_bundle_and_guardrails_api(tmp_path: Path, monkeypatch) -> None:
    project = tmp_path / "demo"
    (project / "apps" / "demo" / "src").mkdir(parents=True)
    (project / "apps" / "demo" / "eslint.config.cjs").write_text(
        "module.exports = require('@bw-web/eslint-config');\n",
        encoding="utf-8",
    )
    (project / "package.json").write_text(
        json.dumps({"scripts": {"lint": "echo lint"}}), encoding="utf-8"
    )
    (project / "pnpm-lock.yaml").write_text("", encoding="utf-8")
    settings = Settings(home=tmp_path / "home")
    settings.update({"opencodeConfigDir": str(tmp_path / "opencode-config")})
    settings.add_project(str(project), "demo")
    app = create_app(settings)
    client = TestClient(app, headers={"x-agentboard-token": settings.token})
    monkeypatch.setattr("agentboard.services.checks.shutil.which", lambda _name: "pnpm")
    monkeypatch.setattr(
        "agentboard.services.checks.subprocess.run",
        lambda *args, **kwargs: subprocess.CompletedProcess([], 0, "ok", ""),
    )

    run = client.post("/api/checks/run", json={"preset": "lint"}).json()
    bundle = client.get("/api/evidence/bundle").json()
    guardrails = client.get("/api/guardrails").json()

    assert run["ok"] is True
    assert bundle["summary"]["checks"]["passed"] == 1
    assert bundle["summary"]["hasVerificationEvidence"] is True
    assert bundle["checks"][0]["id"] == run["checkRunId"]
    assert guardrails["enabledApps"] == ["demo"]
    assert guardrails["verified"] is True
    assert guardrails["verification"] == "global-enforced"
    assert guardrails["sourceHash"]
    assert guardrails["source"].endswith("guardrails/agent-guard.cjs")
    assert guardrails["count"] >= 11
    assert any(
        rule["id"] == "API-01" and rule["enforced"] for rule in guardrails["rules"]
    )
    assert any(
        rule["id"] == "STYLE-04" and rule["skill"] == "style-guard"
        for rule in guardrails["rules"]
    )
    assert (
        tmp_path / "opencode-config" / "guardrails" / "agent-guard.cjs"
    ).is_file()
    assert (
        tmp_path / "opencode-config" / "guardrails" / "overlay.config.cjs"
    ).is_file()
    # 规则源是全局的，项目仓库不需要任何 agent-guard 文件
    assert not (project / "packages").exists()


def test_guardrails_do_not_fake_enforcement_without_source(
    tmp_path: Path, monkeypatch
) -> None:
    from agentboard.services import guardrails as guardrails_service
    from agentboard.services.guardrails import catalog

    monkeypatch.setattr(
        guardrails_service, "_integration_dir", lambda: tmp_path / "missing-source"
    )
    project = tmp_path / "demo"
    (project / "apps" / "demo" / "src").mkdir(parents=True)
    (project / "apps" / "demo" / "eslint.config.cjs").write_text(
        "module.exports = require('@bw-web/eslint-config');\n", encoding="utf-8"
    )
    settings = Settings(home=tmp_path / "home")
    settings.update({"opencodeConfigDir": str(tmp_path / "opencode-config")})
    settings.add_project(str(project), "demo")

    result = catalog(settings)

    assert result["sourceExists"] is False
    assert result["verified"] is False
    assert result["verification"] == "source-missing"
    assert result["rules"] == []
    assert result["count"] == 0


def test_route_fixtures_roundtrip_and_evaluation(tmp_path: Path) -> None:
    home = tmp_path / "home"
    fixtures = [
        {"text": "按 UI 图实现页面", "expected": "bw-ui"},
        {"text": "接口报错 500", "expected": "api-doctor"},
        {"text": "整理需求文档", "expected": "no-route"},
    ]
    write_route_fixtures(home, fixtures)
    loaded, source, _ = read_route_fixtures(home)
    assert source == "file"
    assert loaded == fixtures

    routes = [
        {
            "agent": "bw-ui",
            "label": "ui",
            "match": "UI\\s*图",
            "flags": "i",
            "blockedBy": "报错|500",
        },
        {
            "agent": "api-doctor",
            "label": "api",
            "match": "报错|500",
            "flags": "i",
        },
    ]
    result = evaluate_route_table(loaded, routes)

    assert result["total"] == 3
    assert result["passed"] == 3
    assert result["accuracy"] == 1.0


def test_classify_ocr_text_splits_api_error_and_ui() -> None:
    api = classify_ocr_text(
        "Request URL: https://example.com/api/orders\nStatus Code: 500\nGET /api/orders 500"
    )
    ui = classify_ocr_text("新建订单\n客户名称 请输入\n保存 取消")
    unknown = classify_ocr_text("   ")

    assert api["kind"] == "api_error"
    assert ui["kind"] == "ui"
    assert unknown["kind"] == "unknown"
