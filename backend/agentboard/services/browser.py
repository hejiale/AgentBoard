"""External Chromium browser (Edge/Chrome) driven over CDP.

The browser is a normal, visible Edge/Chrome window with its own profile, so
login state and extensions behave like a real user session. Playwright attaches
over CDP only to collect console/network events; screenshots use raw CDP so they
do not depend on Playwright's viewport bookkeeping.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import math
import os
import re
import subprocess
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from agentboard.config import Settings

log = logging.getLogger("agentboard.browser")

CANDIDATES = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"),
)

SAFE_SHOT_RE = re.compile(r"^[0-9A-Za-z._-]+\.png$")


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
            self._record("pageerror", {"level": "error", "text": str(error)})

        def on_request_failed(request) -> None:
            failure = request.failure or ""
            self._record(
                "requestfailed",
                {"level": "error", "text": f"{request.method} {request.url} — {failure}"},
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
        async with self._lock:
            await self._ensure()
            page = self._page
            assert page is not None
            assert self._cdp is not None
            log.info("browser open: %s (%sx%s)", url, width, height)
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

    async def snapshot(self, full_page: bool = True) -> dict[str, Any]:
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

    async def _screenshot(self, full_page: bool) -> dict[str, Any]:
        page = self._page
        if page is None or self._cdp is None:
            raise BrowserError("浏览器尚未打开页面")
        name = f"shot-{datetime.now():%Y%m%d-%H%M%S-%f}.png"
        path = self.settings.shots_dir / name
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
        self._last_shot = name
        self._prune_shots()
        size = path.stat().st_size if path.exists() else 0
        return {
            "file": name,
            "url": f"/api/browser/shots/{name}",
            "bytes": size,
            "fullPage": full_page,
        }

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

    async def close(self) -> dict[str, Any]:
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