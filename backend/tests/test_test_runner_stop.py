from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from agentboard.config import Settings
from agentboard.services.test_runner import TestCaseRunner as Runner


class _Store:
    def __init__(self, records: dict[str, dict[str, Any]]) -> None:
        self.records = records

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        return self.records.get(run_id)


def test_stop_only_cancels_the_requested_active_run(tmp_path: Path) -> None:
    async def scenario() -> None:
        store = _Store(
            {
                "run-a": {"id": "run-a", "status": "running"},
                "run-b": {"id": "run-b", "status": "running"},
                "run-c": {"id": "run-c", "status": "passed"},
            }
        )
        runner = Runner(Settings(home=tmp_path / "home"), None, store)  # type: ignore[arg-type]
        task = asyncio.create_task(asyncio.sleep(30))
        runner._task = task
        runner._active_run_id = "run-a"

        with pytest.raises(ValueError, match="不是当前正在运行"):
            await runner.stop("run-b")
        assert not task.done()

        old = await runner.stop("run-c")
        assert old and old["status"] == "passed"
        assert not task.done()

        stopped = await runner.stop("run-a")
        assert stopped and stopped["id"] == "run-a"
        assert task.cancelled()

    asyncio.run(scenario())