"""Execute a saved test case with the Browser Lab engine and audit the result."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import time
from pathlib import Path
from typing import Any

from agentboard.config import Settings
from agentboard.services.browser import BrowserManager, BrowserError
from agentboard.services.knowledge import KnowledgeStore
from agentboard.services.test_cases import TestCaseStore
from agentboard.services.test_steps import parse_steps

log = logging.getLogger("agentboard.test_runner")


class TestCaseRunner:
    def __init__(
        self,
        settings: Settings,
        browser: BrowserManager,
        store: TestCaseStore,
        knowledge: KnowledgeStore | None = None,
    ) -> None:
        self.settings = settings
        self.browser = browser
        self.store = store
        self.knowledge = knowledge
        self._task: asyncio.Task[None] | None = None
        self._active_run_id: str | None = None

    async def start(self, case_id: str) -> dict[str, Any]:
        if self._task is not None and not self._task.done():
            raise ValueError("已有测试用例正在执行，请等待完成或先停止")
        case = self.store.get(case_id)
        if case is None:
            raise ValueError("测试用例不存在")
        project = self.settings.project_by_id(case["projectId"])
        if project is None:
            raise ValueError("用例所属项目不存在，请先检查项目配置")
        run = self.store.create_run(case_id, case["projectId"])
        run_id = str(run["id"])
        artifact_dir = self.settings.tests_dir / run_id
        self._active_run_id = run_id
        self._task = asyncio.create_task(
            self._execute(run_id, case, artifact_dir),
            name=f"test-case-run-{run_id}",
        )
        return run

    def get_run(self, run_id: str) -> dict[str, Any]:
        run = self.store.get_run(run_id)
        if run is None:
            raise ValueError("执行记录不存在")
        return run

    def list_runs(
        self,
        case_id: str | None = None,
        project_id: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        return self.store.list_runs(case_id, project_id, limit)

    async def stop(self, run_id: str | None = None) -> dict[str, Any] | None:
        task = self._task
        active_run_id = self._active_run_id
        if run_id:
            record = self.store.get_run(run_id)
            if record is None:
                raise ValueError("执行记录不存在")
            if active_run_id and active_run_id != run_id:
                if record.get("status") == "running":
                    raise ValueError("该执行记录不是当前正在运行的任务")
                return record
        else:
            record = self.store.get_run(active_run_id) if active_run_id else None
        if task is None or task.done():
            return record
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        except Exception:  # noqa: BLE001
            pass
        return self.store.get_run(run_id or active_run_id) if (run_id or active_run_id) else None

    async def shutdown(self) -> None:
        await self.stop()

    async def _execute(
        self,
        run_id: str,
        case: dict[str, Any],
        artifact_dir: Path,
    ) -> None:
        started = time.perf_counter()
        password = self.store.password_for_case(str(case["id"]))
        steps = parse_steps(case.get("steps") or "")
        try:
            result = await self.browser.run_test_case(
                str(case["url"]),
                steps,
                username=str(case.get("username") or ""),
                password=password,
                width=1440,
                height=900,
                run_id=run_id,
                artifact_dir=artifact_dir,
            )
            for step in result.get("steps") or []:
                self.store.add_run_step(
                    run_id,
                    step_index=int(step["index"]),
                    action=str(step["action"]),
                    raw=str(step["raw"]),
                    status=str(step["status"]),
                    duration_ms=int(step.get("durationMs") or 0),
                    error=str(step.get("error") or ""),
                )
            for event in result.get("events") or []:
                self.store.add_run_event(run_id, event)
            for shot in result.get("screenshots") or []:
                path = artifact_dir / str(shot["file"])
                self.store.add_run_artifact(
                    run_id,
                    kind="screenshot",
                    path=str(path),
                    bytes_size=int(shot.get("bytes") or 0),
                    sha256=_sha256(path),
                )
            login = result.get("login") or {}
            page = result.get("page") or {}
            self.store.finish_run(
                run_id,
                status="passed" if result.get("ok") else "failed",
                duration_ms=int((time.perf_counter() - started) * 1000),
                error=str(result.get("error") or ""),
                login_ok=bool(login.get("ok")),
                login_message=str(login.get("message") or ""),
                page_url=page.get("url"),
                page_title=page.get("title"),
                http_status=page.get("status"),
            )
        except asyncio.CancelledError:
            self.store.finish_run(
                run_id,
                status="cancelled",
                duration_ms=int((time.perf_counter() - started) * 1000),
                error="执行已取消",
            )
            raise
        except BrowserError as exc:
            self.store.finish_run(
                run_id,
                status="error",
                duration_ms=int((time.perf_counter() - started) * 1000),
                error=str(exc),
            )
        except Exception as exc:  # noqa: BLE001 - audit failures must not kill the app
            self.store.finish_run(
                run_id,
                status="error",
                duration_ms=int((time.perf_counter() - started) * 1000),
                error=f"{type(exc).__name__}: {exc}"[:500],
            )
        finally:
            self._active_run_id = None
            self._task = None
            self._index_run(run_id)

    def _index_run(self, run_id: str) -> None:
        if self.knowledge is None:
            return
        try:
            self.knowledge.index_run(run_id)
            run = self.store.get_run(run_id)
            if run and run.get("status") == "passed":
                self.knowledge.auto_verify_case(str(run.get("caseId") or ""), run_id)
        except Exception as exc:  # noqa: BLE001 - KB indexing must not break a test run
            log.warning("knowledge index failed for %s: %s", run_id, exc)


def _sha256(path: Path) -> str:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return ""