"""External Chromium browser (Edge/Chrome) driven over CDP.

The browser is a normal, visible Edge/Chrome window with its own profile, so
login state and extensions behave like a real user session. Playwright attaches
over CDP only to collect console/network events; screenshots use raw CDP so they
do not depend on Playwright's viewport bookkeeping.

Browser Lab also contains a small automatic crawler: it logs in with the
credentials supplied by the user, walks same-origin links, and writes only the
pages with failed API calls (plus their console/network logs) into the selected
project.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import math
import os
import re
import secrets
import subprocess
import time
from collections import OrderedDict, deque
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse, urlsplit

import httpx

from agentboard.config import Settings
from agentboard.services.browser_urls import (
    is_skippable_link_text,
    normalize_url,
    origin_key,
    scan_candidate,
)
from agentboard.services.test_steps import Step

log = logging.getLogger("agentboard.browser")

CANDIDATES = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"),
)

SAFE_SHOT_RE = re.compile(r"^[0-9A-Za-z._-]+\.png$")
SAFE_SCAN_RE = re.compile(r"^scan-[0-9A-Za-z._-]+$")


class BrowserError(RuntimeError):
    pass


def resolve_executable() -> Path:
    """AgentBoard v1 always uses Microsoft Edge."""
    for candidate in CANDIDATES:
        path = Path(candidate)
        if path.is_file():
            return path
    raise BrowserError(
        "未找到 Microsoft Edge。请先安装 Edge，或确认它在标准安装目录中。"
    )


class BrowserManager:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._lock = asyncio.Lock()
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None
        self._cdp = None
        self._proc: subprocess.Popen[bytes] | None = None
        self._events: deque[dict[str, Any]] = deque(maxlen=500)
        self._last_shot: str | None = None
        self._executable: Path | None = None
        self._scan_task: asyncio.Task[None] | None = None
        self._scan_state: dict[str, Any] | None = None
        self._scan_cancel = False
        self._scan_reports: OrderedDict[str, dict[str, Path]] = OrderedDict()

    # ------------------------------------------------------------- low level
    @property
    def port(self) -> int:
        return self.settings.browser_port

    @property
    def cdp_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def profile_dir(self) -> Path:
        return self.settings.profile_dir

    async def _cdp_alive(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=1.2, trust_env=False) as client:
                response = await client.get(f"{self.cdp_url}/json/version")
                return response.status_code == 200
        except Exception:  # noqa: BLE001
            return False

    async def _spawn(self) -> None:
        executable = resolve_executable()
        self._executable = executable
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        width = int((self.settings.browser.get("viewport") or {}).get("width") or 1280)
        height = int((self.settings.browser.get("viewport") or {}).get("height") or 800)
        args = [
            str(executable),
            f"--remote-debugging-port={self.port}",
            f"--user-data-dir={self.profile_dir}",
            f"--window-size={width},{height}",
            "--window-position=40,40",
            "--remote-allow-origins=*",
            "--no-first-run",
            "--no-default-browser-check",
            "--force-device-scale-factor=1",
            "--disable-background-timer-throttling",
            "--disable-backgrounding-occluded-windows",
            "--disable-renderer-backgrounding",
            "--disable-features=msEdgeSidebarV2,msEdgeIdentityDefaultSettings",
            "about:blank",
        ]
        log.info("launching browser: %s", executable)
        self._proc = subprocess.Popen(  # noqa: ASYNC220 - launching a GUI is non-blocking
            args,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )
        deadline = time.time() + 25
        while time.time() < deadline:
            if await self._cdp_alive():
                return
            if self._proc.poll() is not None:
                raise BrowserError("浏览器进程已退出，请检查可执行文件路径或调试端口占用")
            await asyncio.sleep(0.3)
        raise BrowserError("浏览器启动超时：CDP 端口未就绪")

    async def _connect(self) -> None:
        try:
            from playwright.async_api import async_playwright
        except Exception as exc:
            raise BrowserError(
                "未安装 playwright，无法采集 console / 截图。请在 backend 执行 uv sync。"
            ) from exc

        if self._playwright is None:
            self._playwright = await async_playwright().start()
        log.info("connecting to CDP %s", self.cdp_url)
        self._browser = await asyncio.wait_for(
            self._playwright.chromium.connect_over_cdp(self.cdp_url), timeout=25
        )
        if self._browser.contexts:
            self._context = self._browser.contexts[0]
        else:
            viewport = self.settings.browser.get("viewport") or {}
            self._context = await self._browser.new_context(
                viewport={
                    "width": int(viewport.get("width") or 1280),
                    "height": int(viewport.get("height") or 800),
                }
            )
        pages = self._context.pages
        self._page = pages[0] if pages else await self._context.new_page()
        self._attach(self._page)
        self._cdp = await self._context.new_cdp_session(self._page)

    def _attach(self, page) -> None:
        def on_console(message) -> None:
            location = message.location or {}
            self._record(
                "console",
                {
                    "level": message.type,
                    "text": message.text,
                    "url": location.get("url"),
                    "line": location.get("lineNumber"),
                },
            )

        def on_page_error(error) -> None:
            name = getattr(error, "name", "") or type(error).__name__
            message = getattr(error, "message", "") or str(error)
            stack = getattr(error, "stack", "") or ""
            text = f"{name}: {message}" if name else str(message)
            if stack and stack not in text:
                text = f"{text}\n{stack}"
            self._record("pageerror", {"level": "error", "text": text})

        def on_request_failed(request) -> None:
            failure = request.failure or ""
            if "ERR_ABORTED" in failure or "ERR_CANCELED" in failure:
                return
            self._record(
                "requestfailed",
                {
                    "level": "error",
                    "text": f"{request.method} {request.url} — {failure}",
                    "url": request.url,
                    "resource": getattr(request, "resource_type", None),
                },
            )

        def on_response(response) -> None:
            if response.status >= 400:
                self._record(
                    "http",
                    {
                        "level": "error" if response.status >= 500 else "warning",
                        "text": f"{response.status} {response.request.method} {response.url}",
                        "status": response.status,
                        "url": response.url,
                        "resource": getattr(response.request, "resource_type", None),
                    },
                )

        page.on("console", on_console)
        page.on("pageerror", on_page_error)
        page.on("requestfailed", on_request_failed)
        page.on("response", on_response)

    def _record(self, kind: str, payload: dict[str, Any]) -> None:
        self._events.append(
            {
                "kind": kind,
                "at": datetime.now().isoformat(timespec="milliseconds"),
                **payload,
            }
        )

    async def _ensure(self) -> None:
        if self._page is not None and not self._page.is_closed():
            return
        await self._reset_connection()
        if not await self._cdp_alive():
            await self._spawn()
        await self._connect()

    async def _reset_connection(self) -> None:
        self._browser = None
        self._context = None
        self._page = None
        self._cdp = None
        if self._playwright is not None:
            try:
                await self._playwright.stop()
            except Exception as exc:  # noqa: BLE001
                log.debug("playwright stop failed: %s", exc)
            self._playwright = None

    # ----------------------------------------------------------------- public
    async def status(self) -> dict[str, Any]:
        alive = await self._cdp_alive()
        page = self._page
        title = None
        url = None
        if page is not None and not page.is_closed():
            try:
                title = await asyncio.wait_for(page.title(), timeout=3)
                url = page.url
            except Exception as exc:  # noqa: BLE001
                log.debug("read page status failed: %s", exc)
        try:
            executable = str(self._executable) if self._executable else str(resolve_executable())
        except BrowserError:
            executable = None
        return {
            "running": alive and page is not None and not page.is_closed(),
            "cdp": alive,
            "port": self.port,
            "executable": executable,
            "url": url,
            "title": title,
            "profileDir": str(self.profile_dir),
            "events": len(self._events),
            "lastShot": self._last_shot,
        }

    async def open(
        self,
        url: str,
        *,
        width: int = 1280,
        height: int = 800,
        full_page: bool = True,
        wait_ms: int = 1200,
    ) -> dict[str, Any]:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            raise BrowserError("只允许打开 http / https 页面")
        if self._scan_task is not None and not self._scan_task.done():
            raise BrowserError("自动巡检正在进行，请先停止巡检")
        async with self._lock:
            await self._ensure()
            page = self._page
            assert page is not None
            log.info("browser open: %s (%sx%s)", url, width, height)
            await self._apply_viewport(width, height)

            self._events.clear()
            response = None
            warning = None
            try:
                response = await asyncio.wait_for(
                    page.goto(url, wait_until="domcontentloaded", timeout=45000),
                    timeout=55,
                )
            except Exception as exc:  # noqa: BLE001
                warning = f"页面加载未完成: {exc}"
            if wait_ms:
                await page.wait_for_timeout(wait_ms)
            shot = await asyncio.wait_for(self._screenshot_retry(full_page), timeout=60)
            try:
                title = await asyncio.wait_for(page.title(), timeout=5)
            except Exception:  # noqa: BLE001
                title = None
            try:
                current_url = page.url
            except Exception:  # noqa: BLE001
                current_url = None
            return {
                "ok": response is not None and response.status < 400,
                "status": response.status if response is not None else None,
                "warning": warning,
                "url": current_url,
                "title": title,
                "executable": str(self._executable) if self._executable else None,
                "events": list(self._events),
                "screenshot": shot,
            }

    def events(self) -> list[dict[str, Any]]:
        return list(self._events)

    async def snapshot(self, full_page: bool = True) -> dict[str, Any]:
        if self._scan_task is not None and not self._scan_task.done():
            raise BrowserError("自动巡检正在进行，请先停止巡检")
        async with self._lock:
            await self._ensure()
            shot = await asyncio.wait_for(self._screenshot_retry(full_page), timeout=60)
            page = self._page
            title = None
            if page is not None:
                try:
                    title = await asyncio.wait_for(page.title(), timeout=5)
                except Exception:  # noqa: BLE001
                    title = None
            return {
                "ok": True,
                "url": page.url if page else None,
                "title": title,
                "events": list(self._events),
                "screenshot": shot,
            }

    async def _apply_viewport(self, width: int, height: int) -> None:
        if self._cdp is None:
            return
        try:
            await asyncio.wait_for(
                self._cdp.send(
                    "Emulation.setDeviceMetricsOverride",
                    {
                        "width": width,
                        "height": height,
                        "deviceScaleFactor": 1,
                        "mobile": False,
                        "screenWidth": width,
                        "screenHeight": height,
                    },
                ),
                timeout=10,
            )
        except Exception as exc:  # noqa: BLE001
            log.warning("viewport emulation failed: %s", exc)

    async def _capture(
        self,
        directory: Path,
        url_prefix: str,
        full_page: bool,
        *,
        prefix: str = "shot",
    ) -> dict[str, Any]:
        page = self._page
        if page is None or self._cdp is None:
            raise BrowserError("浏览器尚未打开页面")
        directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now()
        name = f"{prefix}-{stamp:%Y%m%d-%H%M%S}-{stamp.microsecond:06d}.png"
        path = directory / name
        params: dict[str, Any] = {
            "format": "png",
            "fromSurface": True,
            "captureBeyondViewport": full_page,
        }
        if full_page:
            metrics = await asyncio.wait_for(
                self._cdp.send("Page.getLayoutMetrics"), timeout=10
            )
            size = metrics.get("cssContentSize") or metrics.get("contentSize") or {}
            width = min(math.ceil(size.get("width") or 1280), 3000)
            height = min(math.ceil(size.get("height") or 800), 12000)
            params["clip"] = {"x": 0, "y": 0, "width": width, "height": height, "scale": 1}
        result = await asyncio.wait_for(
            self._cdp.send("Page.captureScreenshot", params), timeout=30
        )
        path.write_bytes(base64.b64decode(result["data"]))
        if directory == self.settings.shots_dir:
            self._last_shot = name
            self._prune_shots()
        size = path.stat().st_size if path.exists() else 0
        return {
            "file": name,
            "url": f"{url_prefix.rstrip('/')}/{name}",
            "bytes": size,
            "fullPage": full_page,
        }

    async def _screenshot(self, full_page: bool) -> dict[str, Any]:
        return await self._capture(
            self.settings.shots_dir, "/api/browser/shots", full_page, prefix="shot"
        )

    async def _screenshot_retry(self, full_page: bool) -> dict[str, Any]:
        try:
            return await self._screenshot(full_page)
        except Exception as exc:  # noqa: BLE001
            log.warning("screenshot failed, reconnecting once: %s", exc)
            await self._reset_connection()
            await self._ensure()
            return await self._screenshot(full_page)

    def _prune_shots(self, keep: int = 200) -> None:
        try:
            files = sorted(
                self.settings.shots_dir.glob("shot-*.png"),
                key=lambda path: path.stat().st_mtime,
                reverse=True,
            )
            for stale in files[keep:]:
                stale.unlink(missing_ok=True)
        except OSError:
            pass

    async def run_test_case(
        self,
        url: str,
        steps: list[Step],
        *,
        username: str = "",
        password: str = "",
        width: int = 1440,
        height: int = 900,
        run_id: str,
        artifact_dir: Path,
    ) -> dict[str, Any]:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            raise BrowserError("测试用例只支持 http / https 页面")

        async with self._lock:
            await self._ensure()
            page = self._page
            assert page is not None
            await self._apply_viewport(width, height)
            self._events.clear()
            artifact_dir.mkdir(parents=True, exist_ok=True)
            url_prefix = f"/api/test-cases/runs/{run_id}/artifacts"
            last_status: int | None = None

            try:
                response = await asyncio.wait_for(
                    page.goto(url, wait_until="domcontentloaded", timeout=30000),
                    timeout=40,
                )
                last_status = response.status if response is not None else None
            except Exception as exc:  # noqa: BLE001
                return {
                    "ok": False,
                    "error": f"打开页面失败：{str(exc).splitlines()[0][:400]}",
                    "login": {
                        "attempted": False,
                        "ok": False,
                        "message": "页面未打开",
                    },
                    "steps": [],
                    "events": list(self._events),
                    "screenshots": [],
                    "page": {
                        "url": self._page_url(page),
                        "title": None,
                        "status": None,
                    },
                }

            await page.wait_for_timeout(800)
            origin = origin_key(normalize_url(url) or url)
            login = await self._auto_login(page, username, password)
            if username and password and not self._login_succeeded(login):
                login = await self._login_on_login_page(
                    page,
                    url,
                    origin,
                    username,
                    password,
                    login,
                )
            screenshots: list[dict[str, Any]] = []
            if login.get("attempted") and not login.get("ok"):
                shot = await self._safe_test_screenshot(
                    artifact_dir, url_prefix, "login-failed"
                )
                if shot:
                    screenshots.append(shot)
                return {
                    "ok": False,
                    "error": f"自动登录失败：{login.get('message') or '未知原因'}",
                    "login": login,
                    "steps": [],
                    "events": list(self._events),
                    "screenshots": screenshots,
                    "page": {
                        "url": self._page_url(page),
                        "title": await self._page_title(page),
                        "status": last_status,
                    },
                }
            await page.wait_for_timeout(300)

            step_results: list[dict[str, Any]] = []
            ok = True
            error = ""
            for index, step in enumerate(steps, start=1):
                step_started = time.perf_counter()
                step_error = ""
                status = "passed"
                try:
                    if step.action == "comment":
                        status = "skipped"
                    elif step.action == "wait":
                        await page.wait_for_timeout(int(step.arg))
                    elif step.action == "click":
                        await self._test_click(page, step.arg)
                    elif step.action == "fill":
                        await self._test_fill(page, step.selector, step.value)
                    elif step.action == "press":
                        await page.keyboard.press(step.arg)
                    elif step.action == "goto":
                        target = urljoin(page.url, step.arg)
                        response = await asyncio.wait_for(
                            page.goto(
                                target,
                                wait_until="domcontentloaded",
                                timeout=20000,
                            ),
                            timeout=30,
                        )
                        if response is not None:
                            last_status = response.status
                        await page.wait_for_timeout(500)
                    elif step.action == "assert":
                        if step.arg == "no-api-error":
                            issues = [
                                event
                                for event in self._events
                                if self._is_api_error(event)
                            ]
                            if issues:
                                raise RuntimeError(
                                    f"检测到 {len(issues)} 个接口异常："
                                    f"{issues[-1].get('text')}"
                                )
                        elif step.arg == "no-console-error":
                            issues = [
                                event
                                for event in self._events
                                if event.get("kind") in ("console", "pageerror")
                                and event.get("level") == "error"
                            ]
                            if issues:
                                raise RuntimeError(
                                    f"检测到 {len(issues)} 个 console error："
                                    f"{issues[-1].get('text')}"
                                )
                        elif step.arg.startswith("text="):
                            text = step.arg[5:]
                            await page.get_by_text(text, exact=False).first.wait_for(
                                state="visible", timeout=5000
                            )
                        else:
                            raise RuntimeError(f"不支持的断言：{step.arg}")
                    elif step.action == "screenshot":
                        shot = await asyncio.wait_for(
                            self._capture_scan_retry(
                                artifact_dir,
                                url_prefix,
                                True,
                                prefix=f"step-{index:02d}",
                            ),
                            timeout=60,
                        )
                        screenshots.append(shot)
                    else:
                        raise RuntimeError(f"不支持的动作：{step.action}")
                except Exception as exc:  # noqa: BLE001
                    step_error = str(exc).splitlines()[0][:400]
                    status = "failed"
                    ok = False
                    error = f"第 {index} 步失败：{step_error}"
                duration_ms = int((time.perf_counter() - step_started) * 1000)
                step_results.append(
                    {
                        "index": index,
                        "action": step.action,
                        "raw": step.raw,
                        "status": status,
                        "durationMs": duration_ms,
                        "error": step_error,
                    }
                )
                if status == "failed":
                    break

            if not screenshots:
                shot = await self._safe_test_screenshot(
                    artifact_dir, url_prefix, "final"
                )
                if shot:
                    screenshots.append(shot)

            return {
                "ok": ok,
                "error": error,
                "login": login,
                "steps": step_results,
                "events": list(self._events),
                "screenshots": screenshots,
                "page": {
                    "url": self._page_url(page),
                    "title": await self._page_title(page),
                    "status": last_status,
                },
            }

    async def _safe_test_screenshot(
        self,
        artifact_dir: Path,
        url_prefix: str,
        prefix: str,
    ) -> dict[str, Any] | None:
        try:
            return await asyncio.wait_for(
                self._capture_scan_retry(
                    artifact_dir,
                    url_prefix,
                    True,
                    prefix=prefix,
                ),
                timeout=60,
            )
        except Exception as exc:  # noqa: BLE001
            log.warning("test-case screenshot failed: %s", exc)
            return None

    async def _test_click(self, page, selector: str) -> None:
        if selector.startswith("text="):
            await page.get_by_text(selector[5:], exact=False).first.click(
                timeout=5000
            )
            return
        if selector.startswith("css="):
            await page.locator(selector[4:]).first.click(timeout=5000)
            return
        raise RuntimeError("click 暂只支持 text= 或 css= 选择器")

    async def _test_fill(self, page, selector: str, value: str) -> None:
        if selector.startswith("css="):
            await page.locator(selector[4:]).first.fill(value, timeout=5000)
            return
        if selector.startswith("text="):
            text = selector[5:]
            locator = page.get_by_placeholder(text)
            if await locator.count() == 0:
                locator = page.get_by_label(text)
            if await locator.count() == 0:
                raise RuntimeError(f"找不到输入框：{selector}")
            await locator.first.fill(value, timeout=5000)
            return
        raise RuntimeError("fill 暂只支持 text= 或 css= 选择器")

    # ------------------------------------------------------------ scan jobs
    def scan_status(self) -> dict[str, Any] | None:
        if self._scan_state is None:
            return None
        return json.loads(json.dumps(self._scan_state, ensure_ascii=False, default=str))

    async def start_scan(
        self,
        url: str,
        *,
        project: dict[str, Any],
        username: str = "",
        password: str = "",
        width: int = 1440,
        height: int = 900,
        full_page: bool = True,
        wait_ms: int = 1000,
        max_pages: int = 30,
    ) -> dict[str, Any]:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise BrowserError("只允许巡检 http / https 页面")
        project_raw = str(project.get("path") or "").strip()
        if not project_raw:
            raise BrowserError("项目目录为空，请重新选择项目")
        project_path = Path(project_raw)
        if not project_path.is_dir():
            raise BrowserError(f"项目目录不存在：{project_path}")
        if self._scan_task is not None and not self._scan_task.done():
            raise BrowserError("已有巡检任务正在进行，请先停止或等待完成")

        stamp = datetime.now()
        scan_id = f"scan-{stamp:%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"
        log_dir = self.settings.logs_dir / "browser-lab" / scan_id
        shot_dir = project_path / ".agentboard" / "browser-lab" / scan_id / "shots"
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            shot_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise BrowserError(f"无法创建巡检日志/截图目录：{exc}") from exc
        self._scan_reports[scan_id] = {"logs": log_dir, "shots": shot_dir}
        while len(self._scan_reports) > 20:
            self._scan_reports.popitem(last=False)

        now = datetime.now().isoformat(timespec="seconds")
        state: dict[str, Any] = {
            "id": scan_id,
            "state": "running",
            "phase": "starting",
            "message": "正在启动 Edge 并连接 CDP…",
            "url": url,
            "projectId": project.get("id"),
            "projectName": project.get("name"),
            "projectPath": str(project_path),
            "reportDir": str(log_dir),
            "screenshotDir": str(shot_dir),
            "startedAt": now,
            "finishedAt": None,
            "durationMs": None,
            "login": {
                "attempted": False,
                "ok": False,
                "message": "未填写账号密码，跳过自动登录",
            },
            "pages": [],
            "visited": 0,
            "total": 1,
            "issues": 0,
            "networkErrors": 0,
            "consoleErrors": 0,
            "currentUrl": None,
            "error": None,
        }
        self._scan_state = state
        self._scan_cancel = False
        self._scan_task = asyncio.create_task(
            self._run_scan(
                state=state,
                project=project,
                username=username,
                password=password,
                width=width,
                height=height,
                full_page=full_page,
                wait_ms=wait_ms,
                max_pages=max(1, min(max_pages, 200)),
            ),
            name=f"browser-scan-{scan_id}",
        )
        return self.scan_status() or state

    async def stop_scan(self) -> dict[str, Any] | None:
        task = self._scan_task
        if task is None or task.done():
            return self.scan_status()
        self._scan_cancel = True
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        except Exception:  # noqa: BLE001
            pass
        return self.scan_status()

    def _scan_report(self, scan_id: str) -> dict[str, Path]:
        entry = self._scan_reports.get(scan_id)
        if entry is not None:
            return entry
        report = self.settings.logs_dir / "browser-lab" / scan_id / "report.json"
        if not report.is_file():
            raise ValueError("巡检报告不存在或已过期")
        try:
            data = json.loads(report.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"巡检报告无法读取：{exc}") from exc
        shots = Path(str(data.get("screenshotDir") or report.parent / "shots"))
        entry = {"logs": report.parent, "shots": shots}
        self._scan_reports[scan_id] = entry
        while len(self._scan_reports) > 20:
            self._scan_reports.popitem(last=False)
        return entry

    def scan_shot_path(self, scan_id: str, name: str) -> Path:
        if not SAFE_SCAN_RE.match(scan_id) or not SAFE_SHOT_RE.match(name):
            raise ValueError("非法的巡检截图路径")
        entry = self._scan_report(scan_id)
        path = entry["shots"] / name
        if not path.is_file():
            raise ValueError("截图不存在")
        return path

    def reveal_scan(self, scan_id: str, kind: str = "logs") -> None:
        if not SAFE_SCAN_RE.match(scan_id) or kind not in {"logs", "shots"}:
            raise ValueError("非法的巡检报告")
        entry = self._scan_report(scan_id)
        folder = entry[kind]
        if not folder.is_dir():
            raise ValueError("巡检目录不存在或已过期")
        try:
            if hasattr(os, "startfile"):
                os.startfile(str(folder))  # noqa: S606 - local desktop tool
                return
            subprocess.Popen(["explorer", str(folder)])  # noqa: S607 - Windows fallback
        except OSError as exc:
            raise ValueError(f"无法打开巡检目录：{exc}") from exc

    # --------------------------------------------------------- scan internals
    async def _run_scan(
        self,
        *,
        state: dict[str, Any],
        project: dict[str, Any],
        username: str,
        password: str,
        width: int,
        height: int,
        full_page: bool,
        wait_ms: int,
        max_pages: int,
    ) -> None:
        report_dir = Path(state["reportDir"])
        shot_dir = Path(state["screenshotDir"])
        log_path = report_dir / "scan.log"

        def write_log(text: str) -> None:
            try:
                with log_path.open("a", encoding="utf-8") as handle:
                    handle.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {text}\n")
            except OSError:
                pass

        def save_report() -> None:
            try:
                self._write_scan_report(state, report_dir)
            except OSError as exc:
                log.debug("write scan report failed: %s", exc)

        started = time.perf_counter()
        write_log(f"scan {state['id']} start: {state['url']}")
        write_log(f"project: {project.get('name')} ({project.get('path')})")
        try:
            async with self._lock:
                state["phase"] = "starting"
                state["message"] = "正在启动 Edge 并连接 CDP…"
                await self._ensure()
                page = self._page
                assert page is not None
                await self._apply_viewport(width, height)

                state["phase"] = "login"
                state["message"] = "正在打开入口页面并尝试自动登录…"
                self._events.clear()
                warning = None
                try:
                    await asyncio.wait_for(
                        page.goto(
                            state["url"], wait_until="domcontentloaded", timeout=30000
                        ),
                        timeout=40,
                    )
                except Exception as exc:  # noqa: BLE001
                    warning = f"入口页面加载未完成：{exc}"
                    write_log(warning)
                if wait_ms:
                    await page.wait_for_timeout(wait_ms)
                state["currentUrl"] = self._page_url(page)

                origin = origin_key(normalize_url(state["url"]) or state["url"])
                login = await self._auto_login(page, username, password)
                login_ok = self._login_succeeded(login)
                if username and password and not login_ok:
                    state["message"] = "入口页没有登录表单，正在查找登录页…"
                    write_log("entry page has no login form, looking for /login")
                    login = await self._login_on_login_page(
                        page,
                        state["url"],
                        origin,
                        username,
                        password,
                        login,
                    )
                    login_ok = self._login_succeeded(login)
                state["login"] = login
                write_log(
                    "login: "
                    + (
                        "skipped"
                        if not login["attempted"]
                        else ("ok" if login["ok"] else "failed")
                    )
                    + " - "
                    + login["message"]
                )
                if wait_ms:
                    await page.wait_for_timeout(max(200, min(wait_ms, 1500)))

                current = self._page_url(page)
                normalized_current = normalize_url(current) if current else None
                start_url = (
                    normalized_current
                    if normalized_current and origin_key(normalized_current) == origin
                    else (normalize_url(state["url"]) or state["url"])
                )
                queue: deque[str] = deque([start_url])
                seen: set[str] = set()
                state["total"] = 1
                state["phase"] = "scanning"
                write_log(f"crawl start: {start_url} (max {max_pages} pages)")
                if warning:
                    state["message"] = warning
                consecutive_failures = 0

                while queue and len(seen) < max_pages:
                    if self._scan_cancel:
                        state["state"] = "cancelled"
                        state["phase"] = "cancelled"
                        state["message"] = "巡检已停止"
                        break
                    target = queue.popleft()
                    if target in seen:
                        continue
                    seen.add(target)
                    index = len(seen)
                    state["currentUrl"] = target
                    state["phase"] = "scanning"
                    state["message"] = f"正在巡检第 {index} 个页面：{target}"
                    write_log(f"page {index}: {target}")
                    self._events.clear()
                    result_status: int | None = None
                    page_error: str | None = None
                    page_started = time.perf_counter()

                    try:
                        if self._page is None or self._page.is_closed():
                            await self._ensure()
                        page = self._page
                        assert page is not None
                        response = await asyncio.wait_for(
                            page.goto(
                                target,
                                wait_until="domcontentloaded",
                                timeout=25000,
                            ),
                            timeout=35,
                        )
                        result_status = response.status if response is not None else None
                    except Exception as exc:  # noqa: BLE001
                        page_error = str(exc).splitlines()[0][:400]
                        write_log(f"  load error: {page_error}")
                    if page_error:
                        consecutive_failures += 1
                    else:
                        consecutive_failures = 0
                    if consecutive_failures >= 3 and (
                        self._page is None or self._page.is_closed()
                    ):
                        state["state"] = "error"
                        state["phase"] = "error"
                        state["error"] = "浏览器连接中断，巡检提前结束"
                        state["message"] = state["error"]
                        write_log(state["message"])
                        break
                    if wait_ms:
                        try:
                            await page.wait_for_timeout(wait_ms)
                        except Exception:  # noqa: BLE001
                            pass
                    try:
                        await page.wait_for_load_state("networkidle", timeout=2000)
                    except Exception:  # noqa: BLE001
                        pass

                    if username and password and not login_ok:
                        has_password = (
                            await self._visible_input(page, "password") is not None
                        )
                        has_username = (
                            await self._visible_input(page, "username") is not None
                        )
                        if self._looks_like_login_url(target) or (
                            has_password and has_username
                        ):
                            state["phase"] = "login"
                            state["message"] = f"检测到登录页，正在自动登录：{target}"
                            write_log(f"  login page detected: {target}")
                            login = await self._auto_login(page, username, password)
                            if not self._login_succeeded(login):
                                login = await self._login_on_login_page(
                                    page,
                                    state["url"],
                                    origin,
                                    username,
                                    password,
                                    login,
                                )
                            if self._login_succeeded(login):
                                login_ok = True
                                state["login"] = login
                                post_login = self._page_url(page)
                                write_log(
                                    f"  login succeeded during crawl: {post_login}"
                                )
                                if post_login and origin_key(post_login) == origin:
                                    if post_login in seen:
                                        seen.discard(post_login)
                                    queue.clear()
                                    queue.append(post_login)
                                    state["total"] = len(seen) + 1
                                self._events.clear()
                                state["phase"] = "scanning"
                                continue
                            state["phase"] = "scanning"

                    events = list(self._events)
                    title = await self._page_title(page)
                    final_url = self._page_url(page)
                    try:
                        links = await self._collect_links(page, origin)
                    except Exception as exc:  # noqa: BLE001
                        log.debug("collect links failed: %s", exc)
                        links = []
                    for link in links:
                        if link in seen or link in queue:
                            continue
                        if len(seen) + len(queue) >= max_pages * 4:
                            break
                        queue.append(link)
                    state["total"] = max(len(seen), len(seen) + len(queue))

                    console_events = [
                        event
                        for event in events
                        if event["kind"] in ("console", "pageerror")
                    ]
                    network_events = [
                        event
                        for event in events
                        if event["kind"] in ("http", "requestfailed")
                    ]
                    console_errors = [
                        event for event in console_events if event.get("level") == "error"
                    ]
                    network_errors = [
                        event for event in network_events if event.get("level") == "error"
                    ]
                    api_errors = [event for event in events if self._is_api_error(event)]
                    has_status_error = result_status is not None and result_status >= 400
                    has_network_issue = bool(api_errors) or has_status_error
                    has_issue = (
                        has_network_issue or bool(console_errors) or bool(page_error)
                    )

                    # Rule: only pages with failed API calls get a screenshot.
                    screenshot = None
                    if has_network_issue:
                        state["phase"] = "screenshot"
                        state["message"] = f"检测到接口报错，正在截图：{target}"
                        write_log("  api error detected, taking screenshot")
                        try:
                            screenshot = await asyncio.wait_for(
                                self._capture_scan_retry(
                                    shot_dir,
                                    f"/api/browser/scans/{state['id']}/shots",
                                    full_page,
                                    prefix=f"page-{index:02d}",
                                ),
                                timeout=80,
                            )
                            write_log(f"  screenshot saved: {screenshot['file']}")
                        except Exception as exc:  # noqa: BLE001
                            page_error = page_error or f"截图失败：{exc}"
                            write_log(f"  screenshot failed: {exc}")
                        page = self._page or page
                        state["phase"] = "scanning"

                    duration_ms = int((time.perf_counter() - page_started) * 1000)
                    state["pages"].append(
                        {
                            "url": target,
                            "finalUrl": final_url,
                            "title": title,
                            "status": result_status,
                            "ok": page_error is None and not has_status_error,
                            "hasIssues": has_issue,
                            "hasNetworkIssues": has_network_issue,
                            "error": page_error,
                            "durationMs": duration_ms,
                            "events": events,
                            "consoleErrors": len(console_errors),
                            "networkErrors": len(network_errors),
                            "apiErrors": len(api_errors),
                            "screenshot": screenshot,
                        }
                    )
                    state["visited"] = len(seen)
                    if has_issue:
                        state["issues"] = int(state["issues"]) + 1
                    state["networkErrors"] = int(state["networkErrors"]) + len(api_errors)
                    state["consoleErrors"] = int(state["consoleErrors"]) + len(
                        console_errors
                    )
                    for event in events:
                        if event.get("level") == "error":
                            write_log(f"  {event['kind']}: {event.get('text')}")
                    save_report()

                if state["state"] == "running":
                    state["state"] = "done"
                    state["phase"] = "done"
                    total_pages = len(state["pages"])
                    limit_note = "（达到页面上限）" if queue else ""
                    state["message"] = (
                        f"巡检完成{limit_note}：{total_pages} 个页面，{state['issues']} 个异常"
                        if total_pages
                        else "巡检完成：没有发现可访问的页面"
                    )
                write_log(state["message"])
        except asyncio.CancelledError:
            state["state"] = "cancelled"
            state["phase"] = "cancelled"
            state["message"] = "巡检已停止"
            write_log("scan cancelled")
            save_report()
            raise
        except Exception as exc:  # noqa: BLE001
            state["state"] = "error"
            state["phase"] = "error"
            state["error"] = str(exc)
            state["message"] = f"巡检失败：{exc}"
            write_log(f"scan failed: {exc}")
        finally:
            state["finishedAt"] = datetime.now().isoformat(timespec="seconds")
            state["currentUrl"] = None
            state["durationMs"] = int((time.perf_counter() - started) * 1000)
            save_report()
            write_log(f"scan finish in {state['durationMs']}ms")
            self._scan_cancel = False

    async def _capture_scan_retry(
        self,
        directory: Path,
        url_prefix: str,
        full_page: bool,
        *,
        prefix: str,
    ) -> dict[str, Any]:
        try:
            return await self._capture(
                directory, url_prefix, full_page, prefix=prefix
            )
        except Exception as exc:  # noqa: BLE001
            log.warning("scan screenshot failed, reconnecting once: %s", exc)
            await self._reset_connection()
            await self._ensure()
            return await self._capture(
                directory, url_prefix, full_page, prefix=prefix
            )

    @staticmethod
    def _is_api_error(event: dict[str, Any]) -> bool:
        kind = event.get("kind")
        resource = event.get("resource")
        if resource is not None and resource not in ("xhr", "fetch", "document"):
            return False
        if kind == "requestfailed":
            return True
        if kind == "http":
            return bool(event.get("status") and int(event["status"]) >= 400)
        return False

    @staticmethod
    def _page_url(page) -> str | None:
        try:
            return page.url
        except Exception:  # noqa: BLE001
            return None

    @staticmethod
    async def _page_title(page) -> str | None:
        try:
            return await asyncio.wait_for(page.title(), timeout=5)
        except Exception:  # noqa: BLE001
            return None

    async def _visible_input(self, page, kind: str):
        try:
            handle = await page.evaluate_handle(
                """
                (kind) => {
                  const visible = (el) => {
                    if (!el) return false;
                    const style = window.getComputedStyle(el);
                    return !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length)
                      && style.visibility !== 'hidden' && style.display !== 'none';
                  };
                  const inputs = Array.from(document.querySelectorAll('input'));
                  if (kind === 'password') {
                    return inputs.find((el) => el.type === 'password' && visible(el)) || null;
                  }
                  if (kind === 'username') {
                    const words = ['user', 'account', 'email', 'login', 'name', 'mobile',
                      'phone', '账号', '用户', '邮箱', '手机'];
                    const filter = (el) => visible(el)
                      && el.type !== 'password'
                      && ['', 'text', 'email', 'tel'].includes(el.type);
                    const password = inputs.find((el) => el.type === 'password' && visible(el));
                    const formScope = password?.closest('form');
                    let textInputs = formScope
                      ? Array.from(formScope.querySelectorAll('input')).filter(filter)
                      : [];
                    if (textInputs.length === 0) {
                      textInputs = inputs.filter(filter);
                    }
                    const blob = (el) => [el.name, el.id, el.placeholder,
                      el.getAttribute('aria-label'), el.autocomplete]
                      .filter(Boolean).join(' ').toLowerCase();
                    return textInputs.find((el) => words.some((word) => blob(el).includes(word)))
                      || textInputs.find((el) => el.type === 'email')
                      || textInputs[0] || null;
                  }
                  if (kind === 'submit') {
                    const password = inputs.find((el) => el.type === 'password' && visible(el));
                    const scope = password?.closest('form') || document;
                    const buttons = Array.from(scope.querySelectorAll(
                      "button, input[type='submit'], [role='button']"
                    ));
                    return buttons.find((el) => {
                      if (!visible(el) || el.disabled) return false;
                      const text = (el.innerText || el.value
                        || el.getAttribute('aria-label') || '')
                        .trim().replace(/\\s+/g, '');
                      return el.type === 'submit'
                        || /登录|登陆|login|signin|提交|继续|下一步|next|确认/i.test(text);
                    }) || buttons.find((el) => visible(el) && el.type === 'submit') || null;
                  }
                  return null;
                }
                """,
                kind,
            )
            return handle.as_element()
        except Exception:  # noqa: BLE001
            return None

    async def _click_submit(self, page) -> bool:
        element = await self._visible_input(page, "submit")
        if element is None:
            return False
        try:
            await element.click(timeout=3000)
            return True
        except Exception:  # noqa: BLE001
            return False

    @staticmethod
    def _login_succeeded(result: dict[str, Any]) -> bool:
        return bool(result.get("attempted") and result.get("ok"))

    @staticmethod
    def _looks_like_login_url(url: str) -> bool:
        try:
            parsed = urlsplit(url)
        except ValueError:
            return False
        blob = f"{parsed.path} {parsed.fragment}".lower()
        return any(
            hint in blob for hint in ("login", "signin", "sign-in", "log-in")
        )

    @staticmethod
    def _login_url_candidates(entry_url: str) -> list[str]:
        parsed = urlparse(entry_url)
        if not parsed.scheme or not parsed.netloc:
            return []
        base = f"{parsed.scheme}://{parsed.netloc}"
        path = parsed.path.rstrip("/")
        candidates = []
        if path and path != "/":
            candidates.append(f"{base}{path}/login")
        candidates.append(f"{base}/login")
        return list(dict.fromkeys(candidates))

    async def _find_login_link(
        self, page, origin: tuple[str, str, int]
    ) -> str | None:
        try:
            items = await page.evaluate(
                """
                () => Array.from(document.querySelectorAll('a[href]')).map((a) => ({
                  href: a.href,
                  text: (a.innerText || a.textContent || '').trim().slice(0, 80),
                  visible: !!(a.offsetWidth || a.offsetHeight || a.getClientRects().length),
                }))
                """
            )
        except Exception:  # noqa: BLE001
            return None
        base = self._page_url(page) or ""
        for item in items or []:
            if not item.get("visible"):
                continue
            candidate = scan_candidate(str(item.get("href") or ""), base, origin)
            if candidate is None:
                continue
            text = str(item.get("text") or "").replace(" ", "").lower()
            if self._looks_like_login_url(candidate) or any(
                word in text for word in ("登录", "登陆", "login", "signin")
            ):
                return candidate
        return None

    async def _click_login_trigger(self, page) -> bool:
        try:
            handle = await page.evaluate_handle(
                """
                () => {
                  const visible = (el) => !!(el && (
                    el.offsetWidth || el.offsetHeight || el.getClientRects().length
                  ));
                  const items = Array.from(document.querySelectorAll(
                    "button, a, [role='button']"
                  ));
                  return items.find((el) => {
                    if (!visible(el)) return false;
                    const text = (el.innerText || el.textContent || '')
                      .trim().replace(/\\s+/g, '');
                    if (/退出|登出|logout|signout/i.test(text)) return false;
                    return /登录|登陆|login|signin/i.test(text);
                  }) || null;
                }
                """
            )
            element = handle.as_element()
            if element is None:
                return False
            await element.click(timeout=3000)
            return True
        except Exception:  # noqa: BLE001
            return False

    async def _login_on_login_page(
        self,
        page,
        entry_url: str,
        origin: tuple[str, str, int],
        username: str,
        password: str,
        previous: dict[str, Any],
    ) -> dict[str, Any]:
        """Find the login form/route and try the supplied credentials."""
        if await self._click_login_trigger(page):
            await page.wait_for_timeout(1200)
            result = await self._auto_login(page, username, password)
            if self._login_succeeded(result):
                return result

        candidates: list[str] = []
        link = await self._find_login_link(page, origin)
        if link:
            candidates.append(link)
        for candidate in self._login_url_candidates(entry_url):
            if candidate not in candidates:
                candidates.append(candidate)

        original = self._page_url(page)
        result = previous
        for login_url in candidates:
            if self._looks_like_login_url(self._page_url(page) or ""):
                break
            try:
                await asyncio.wait_for(
                    page.goto(
                        login_url,
                        wait_until="domcontentloaded",
                        timeout=20000,
                    ),
                    timeout=30,
                )
            except Exception as exc:  # noqa: BLE001
                log.debug("login navigation failed: %s", exc)
                continue
            await page.wait_for_timeout(1000)
            if (
                await self._visible_input(page, "password") is None
                and await self._visible_input(page, "username") is None
            ):
                continue
            result = await self._auto_login(page, username, password)
            if self._login_succeeded(result):
                return result

        if (
            original
            and not self._login_succeeded(result)
            and (self._page_url(page) or "") != original
        ):
            try:
                await asyncio.wait_for(
                    page.goto(
                        original,
                        wait_until="domcontentloaded",
                        timeout=20000,
                    ),
                    timeout=30,
                )
                await page.wait_for_timeout(500)
            except Exception:  # noqa: BLE001
                pass
        return result

    async def _auto_login(self, page, username: str, password: str) -> dict[str, Any]:
        if not username or not password:
            return {
                "attempted": False,
                "ok": False,
                "message": "账号或密码未填写完整，跳过自动登录",
            }
        try:
            user_field = await self._visible_input(page, "username")
            pass_field = await self._visible_input(page, "password")
            if user_field is None and pass_field is None:
                return {
                    "attempted": False,
                    "ok": False,
                    "message": "当前页面没有登录表单",
                }
            if user_field is not None and username:
                await user_field.fill(username)
                await page.wait_for_timeout(120)
            if pass_field is None:
                if not await self._click_submit(page):
                    try:
                        await page.keyboard.press("Enter")
                    except Exception:  # noqa: BLE001
                        pass
                for _ in range(20):
                    await page.wait_for_timeout(250)
                    pass_field = await self._visible_input(page, "password")
                    if pass_field is not None:
                        break
                if pass_field is None:
                    return {
                        "attempted": True,
                        "ok": False,
                        "message": "已填写账号，但没有找到密码输入框",
                    }
            if password:
                await pass_field.fill(password)
                await page.wait_for_timeout(120)
            clicked = await self._click_submit(page)
            if not clicked:
                try:
                    await pass_field.press("Enter")
                except Exception:  # noqa: BLE001
                    pass
            try:
                await page.wait_for_load_state("networkidle", timeout=6000)
            except Exception:  # noqa: BLE001
                pass
            await page.wait_for_timeout(800)
            still_login = await self._visible_input(page, "password")
            if still_login is None:
                return {"attempted": True, "ok": True, "message": "已自动登录"}
            return {
                "attempted": True,
                "ok": False,
                "message": "已提交登录，但仍检测到密码输入框（可能有验证码或二次验证）",
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "attempted": True,
                "ok": False,
                "message": f"自动登录失败：{exc}",
            }

    async def _collect_links(
        self, page, origin: tuple[str, str, int]
    ) -> list[str]:
        try:
            items = await page.evaluate(
                """
                () => Array.from(document.querySelectorAll('a[href]')).map((a) => ({
                  href: a.href,
                  text: (a.innerText || a.textContent || '').trim().slice(0, 120),
                  download: a.hasAttribute('download'),
                }))
                """
            )
        except Exception:  # noqa: BLE001
            return []
        base = self._page_url(page) or ""
        links: dict[str, None] = {}
        for item in items or []:
            if item.get("download"):
                continue
            if is_skippable_link_text(str(item.get("text") or "")):
                continue
            candidate = scan_candidate(str(item.get("href") or ""), base, origin)
            if candidate:
                links.setdefault(candidate, None)
        return list(links)

    @staticmethod
    def _write_scan_report(state: dict[str, Any], report_dir: Path) -> None:
        report_dir.mkdir(parents=True, exist_ok=True)
        pages = state.get("pages") or []
        payload = dict(state)
        payload["summary"] = {
            "visited": state.get("visited", 0),
            "issues": state.get("issues", 0),
            "networkErrors": state.get("networkErrors", 0),
            "consoleErrors": state.get("consoleErrors", 0),
            "screenshots": sum(1 for page in pages if page.get("screenshot")),
        }
        (report_dir / "report.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        login = state.get("login") or {}
        shot_dir = Path(str(state.get("screenshotDir") or report_dir / "shots"))

        def screenshot_ref(file_name: str) -> str:
            path = shot_dir / file_name
            try:
                return f"[{file_name}]({path.resolve().as_uri()})"
            except ValueError:
                return file_name

        lines = [
            "# Browser Lab 巡检报告",
            "",
            f"- 入口：{state.get('url')}",
            f"- 项目：{state.get('projectName')} ({state.get('projectPath')})",
            f"- 状态：{state.get('state')} / {state.get('message')}",
            f"- 开始：{state.get('startedAt')}",
            f"- 结束：{state.get('finishedAt') or '—'}",
            f"- 登录：{login.get('message') or '—'}",
            f"- 日志目录：{state.get('reportDir')}",
            f"- 截图目录：{state.get('screenshotDir')}",
            f"- 汇总：{state.get('visited', 0)} 个页面，{state.get('issues', 0)} 个异常，"
            f"{state.get('networkErrors', 0)} 个接口异常，"
            f"{state.get('consoleErrors', 0)} 个 console error",
            "",
            "> 截图规则：只为出现接口报错的页面保存截图。",
            "",
            "| # | 页面 | HTTP | Console | 接口 | 截图 |",
            "|---|---|---|---|---|---|",
        ]
        for index, page in enumerate(pages, start=1):
            screenshot = page.get("screenshot")
            shot_text = screenshot_ref(screenshot["file"]) if screenshot else "—"
            title = (
                str(page.get("title") or "").replace("|", "\\|").replace("\n", " ")[:80]
            )
            url = str(page.get("url") or "").replace("|", "\\|")
            label = f"{title}<br>{url}" if title else url
            status = page.get("status") if page.get("status") is not None else "—"
            lines.append(
                f"| {index} | {label} | {status} | "
                f"{page.get('consoleErrors', 0)} | {page.get('apiErrors', 0)} | {shot_text} |"
            )

        if pages:
            lines.extend(["", "## 页面详情", ""])
            for index, page in enumerate(pages, start=1):
                lines.append(f"### {index}. {page.get('title') or page.get('url')}")
                lines.append("")
                lines.append(f"- URL：{page.get('url')}")
                if page.get("finalUrl") and page.get("finalUrl") != page.get("url"):
                    lines.append(f"- 最终地址：{page.get('finalUrl')}")
                lines.append(
                    f"- HTTP：{page.get('status') if page.get('status') is not None else '—'}"
                    f" · 耗时 {page.get('durationMs', 0)} ms"
                )
                if page.get("error"):
                    lines.append(f"- 错误：{page.get('error')}")
                if page.get("screenshot"):
                    lines.append(f"- 截图：{shot_dir / page['screenshot']['file']}")
                else:
                    lines.append("- 截图：无（没有接口报错）")
                events = page.get("events") or []
                if events:
                    lines.append("")
                    lines.append("| 时间 | 类型 | 级别 | 内容 |")
                    lines.append("|---|---|---|---|")
                    for event in events:
                        text = (
                            str(event.get("text") or "")
                            .replace("|", "\\|")
                            .replace("\n", " ")
                        )
                        lines.append(
                            f"| {event.get('at', '')} | {event.get('kind', '')} | "
                            f"{event.get('level', '')} | {text} |"
                        )
                lines.append("")
        (report_dir / "report.md").write_text(
            "\n".join(lines) + "\n", encoding="utf-8"
        )

    async def close(self) -> dict[str, Any]:
        task = self._scan_task
        if task is not None and not task.done():
            self._scan_cancel = True
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            except Exception:  # noqa: BLE001
                pass
        async with self._lock:
            proc = self._proc
            if self._browser is not None:
                try:
                    await self._browser.close()
                except Exception as exc:  # noqa: BLE001
                    log.debug("browser close failed: %s", exc)
            await self._reset_connection()
            self._events.clear()
            if proc is not None and proc.poll() is None:
                subprocess.run(  # noqa: ASYNC221 - best-effort process cleanup
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                    check=False,
                    capture_output=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            self._proc = None
            return {"ok": True}

    async def shutdown(self) -> None:
        try:
            await self.close()
        except Exception as exc:  # noqa: BLE001
            log.debug("browser shutdown failed: %s", exc)