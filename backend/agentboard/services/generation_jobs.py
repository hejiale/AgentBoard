"""In-memory AI generation jobs with live stdout/stderr snapshots."""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from agentboard.services.opencode import GenerationError, OpenCodeService

JOB_RETENTION_SECONDS = 15 * 60
MAX_JOBS = 30


def _iso(timestamp: float | None) -> str | None:
    if timestamp is None:
        return None
    return datetime.fromtimestamp(timestamp).isoformat(timespec="seconds")


@dataclass
class GenerationJob:
    id: str
    kind: str
    status: str = "running"
    command: str = ""
    cwd: str = ""
    prompt: str = ""
    stdout: list[str] = field(default_factory=list)
    stderr: list[str] = field(default_factory=list)
    markdown: str | None = None
    warnings: list[str] = field(default_factory=list)
    error: str | None = None
    exit_code: int | None = None
    duration_ms: int = 0
    started_at: float = field(default_factory=time.time)
    started_monotonic: float = field(default_factory=time.monotonic)
    finished_at: float | None = None
    log: dict[str, Any] | None = None
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def on_start(self, command: str, cwd: Path, prompt: str) -> None:
        with self.lock:
            self.command = command
            self.cwd = str(cwd)
            self.prompt = prompt

    def on_line(self, stream: str, line: str) -> None:
        with self.lock:
            if stream == "stderr":
                self.stderr.append(line)
            else:
                self.stdout.append(line)

    def finish(self, result: dict[str, Any], duration_ms: int) -> None:
        with self.lock:
            self.status = "done"
            self.markdown = str(result.get("markdown") or "")
            self.warnings = [str(item) for item in (result.get("warnings") or [])]
            self.duration_ms = duration_ms
            self.finished_at = time.time()
            log = result.get("log")
            if isinstance(log, dict):
                self.log = log
                self.exit_code = log.get("exitCode")
            else:
                self.exit_code = 0

    def fail(self, message: str, log: dict[str, Any] | None, duration_ms: int) -> None:
        with self.lock:
            self.status = "error"
            self.error = message
            self.duration_ms = duration_ms
            self.finished_at = time.time()
            if log:
                self.log = log
                self.exit_code = log.get("exitCode")
            else:
                self.exit_code = None

    def light_snapshot(self) -> dict[str, Any]:
        """Small payload for progress polling; keeps prompts/stdout out of it."""

        with self.lock:
            duration = self.duration_ms
            if self.status == "running":
                duration = int((time.monotonic() - self.started_monotonic) * 1000)
            return {
                "id": self.id,
                "kind": self.kind,
                "status": self.status,
                "error": self.error,
                "durationMs": duration,
                "startedAt": _iso(self.started_at),
                "finishedAt": _iso(self.finished_at),
            }

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            duration = self.duration_ms
            if self.status == "running":
                duration = int((time.monotonic() - self.started_monotonic) * 1000)
            stdout = "".join(self.stdout)
            stderr = "".join(self.stderr)
            if self.log:
                stdout = stdout or str(self.log.get("stdout") or "")
                stderr = stderr or str(self.log.get("stderr") or "")
            return {
                "id": self.id,
                "kind": self.kind,
                "status": self.status,
                "command": self.command,
                "cwd": self.cwd,
                "prompt": self.prompt,
                "stdout": stdout,
                "stderr": stderr,
                "markdown": self.markdown,
                "warnings": list(self.warnings),
                "error": self.error,
                "exitCode": self.exit_code,
                "durationMs": duration,
                "startedAt": _iso(self.started_at),
                "finishedAt": _iso(self.finished_at),
            }


class GenerationJobStore:
    """Runs generation in a daemon thread and exposes poll-friendly snapshots."""

    def __init__(self, opencode: OpenCodeService) -> None:
        self._opencode = opencode
        self._jobs: dict[str, GenerationJob] = {}
        self._lock = threading.Lock()

    def start(self, kind: str, payload: dict[str, Any]) -> dict[str, Any]:
        if kind == "agent":
            runner: Callable[..., dict[str, Any]] = self._opencode.generate_agent_markdown
        elif kind == "skill":
            runner = self._opencode.generate_skill_markdown
        elif kind == "test_case":
            runner = self._opencode.generate_test_case_steps
        elif kind == "agent_sync":
            runner = self._opencode.generate_synced_agent
        elif kind == "skill_sync":
            runner = self._opencode.generate_synced_skill
        else:
            raise ValueError(f"未知的生成类型：{kind}")

        job = GenerationJob(id=uuid.uuid4().hex, kind=kind)
        with self._lock:
            self._prune()
            self._jobs[job.id] = job

        thread = threading.Thread(
            target=self._run,
            args=(job, runner, payload),
            daemon=True,
            name=f"agentboard-generation-{job.id[:8]}",
        )
        thread.start()
        return job.snapshot()

    def get(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
        return job.snapshot() if job else None

    def get_many_light(self, job_ids: list[str]) -> list[dict[str, Any]]:
        with self._lock:
            jobs = [self._jobs.get(job_id) for job_id in job_ids]
        return [job.light_snapshot() for job in jobs if job is not None]

    def _run(
        self,
        job: GenerationJob,
        runner: Callable[..., dict[str, Any]],
        payload: dict[str, Any],
    ) -> None:
        started = time.monotonic()
        try:
            result = runner(
                payload,
                on_start=job.on_start,
                on_line=job.on_line,
            )
            job.finish(result, int((time.monotonic() - started) * 1000))
        except GenerationError as exc:
            job.fail(str(exc), exc.log, int((time.monotonic() - started) * 1000))
        except Exception as exc:  # noqa: BLE001 - job errors belong in the snapshot
            job.fail(str(exc), None, int((time.monotonic() - started) * 1000))

    def _prune(self) -> None:
        now = time.time()
        stale = [
            job_id
            for job_id, job in self._jobs.items()
            if job.finished_at is not None
            and now - job.finished_at > JOB_RETENTION_SECONDS
        ]
        for job_id in stale:
            self._jobs.pop(job_id, None)
        while len(self._jobs) > MAX_JOBS:
            oldest = min(self._jobs.values(), key=lambda item: item.started_at)
            self._jobs.pop(oldest.id, None)