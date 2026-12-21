"""Read-only Evidence Bundle across checks, test runs, routes and notes."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from agentboard.config import Settings
from agentboard.services.api_diagnose import resolve_project
from agentboard.services.agent_profiles import read_route_log_with_warning
from agentboard.services.checks import CheckService
from agentboard.services.knowledge import KnowledgeStore
from agentboard.services.test_cases import TestCaseStore


class EvidenceService:
    def __init__(
        self,
        settings: Settings,
        *,
        checks: CheckService | None = None,
        tests: TestCaseStore | None = None,
        knowledge: KnowledgeStore | None = None,
    ) -> None:
        self.settings = settings
        self.checks = checks or CheckService(settings)
        self.tests = tests or TestCaseStore(settings)
        self.knowledge = knowledge or KnowledgeStore(settings)

    def bundle(
        self,
        project_id: str | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        project = resolve_project(self.settings, project_id)
        pid = str(project["id"])
        limit = max(1, min(int(limit or 20), 100))
        checks = self.checks.list_runs(pid, limit)
        test_runs = self.tests.list_runs(project_id=pid, limit=limit)
        route_items, route_warning = read_route_log_with_warning(
            self.settings.home, min(limit, 50)
        )
        annotations = self.knowledge.recent_annotations(pid, min(limit, 20))

        passed_checks = sum(1 for item in checks if item.get("ok"))
        failed_checks = len(checks) - passed_checks
        passed_tests = sum(1 for item in test_runs if item.get("status") == "passed")
        failed_tests = sum(1 for item in test_runs if item.get("status") == "failed")
        has_verification = bool(passed_checks or passed_tests)

        return {
            "projectId": pid,
            "projectName": project.get("name") or "",
            "generatedAt": datetime.now().isoformat(timespec="seconds"),
            "summary": {
                "checks": {
                    "total": len(checks),
                    "passed": passed_checks,
                    "failed": failed_checks,
                },
                "testRuns": {
                    "total": len(test_runs),
                    "passed": passed_tests,
                    "failed": failed_tests,
                },
                "annotations": len(annotations),
                "hasVerificationEvidence": has_verification,
            },
            "checks": checks,
            "testRuns": test_runs,
            "routes": route_items,
            "routeWarning": route_warning,
            "annotations": annotations,
        }

    @staticmethod
    def render_markdown(bundle: dict[str, Any], limit: int = 5) -> str:
        checks = bundle.get("checks") or []
        test_runs = bundle.get("testRuns") or []
        lines = ["## 验证证据"]
        if checks:
            lines.append("")
            lines.append("### 检查 (check_runs)")
            for item in checks[:limit]:
                failures = item.get("failureCount") or len(item.get("failures") or [])
                state = "passed" if item.get("ok") else "failed"
                lines.append(
                    f"- `check:{item.get('id')}` preset={item.get('preset')} "
                    f"state={state} failures={failures}"
                )
                for failure in (item.get("failures") or [])[:3]:
                    location = ":".join(
                        str(part)
                        for part in (
                            failure.get("file") or "",
                            failure.get("line"),
                            failure.get("column"),
                        )
                        if part not in (None, "")
                    )
                    rule = f" [{failure['rule']}]" if failure.get("rule") else ""
                    message = str(failure.get("message") or "").replace("\n", " ")[:160]
                    lines.append(f"  - {location or 'check'}{rule}: {message}")
        else:
            lines.append("- 暂无 check 运行记录")
        if test_runs:
            lines.append("")
            lines.append("### 测试执行 (test_runs)")
            for item in test_runs[:limit]:
                lines.append(
                    f"- `test:{item.get('id')}` case={item.get('caseId')} "
                    f"status={item.get('status')} durationMs={item.get('durationMs')}"
                )
        else:
            lines.append("- 暂无测试执行记录")
        return "\n".join(lines)
