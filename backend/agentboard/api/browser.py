"""Browser Lab endpoints (external Edge/Chrome over CDP)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse

from agentboard.api.deps import get_browser, get_settings
from agentboard.config import Settings
from agentboard.schemas import BrowserOpenPayload
from agentboard.services.browser import SAFE_SHOT_RE, BrowserManager

router = APIRouter(prefix="/browser", tags=["browser"])


@router.get("/status")
async def status(browser: BrowserManager = Depends(get_browser)) -> dict[str, Any]:
    return await browser.status()


@router.post("/open")
async def open_page(
    payload: BrowserOpenPayload, browser: BrowserManager = Depends(get_browser)
) -> dict[str, Any]:
    return await browser.open(
        payload.url,
        width=payload.width,
        height=payload.height,
        full_page=payload.fullPage,
        wait_ms=payload.waitMs,
    )


@router.post("/snapshot")
async def snapshot(
    full_page: bool = Query(default=True), browser: BrowserManager = Depends(get_browser)
) -> dict[str, Any]:
    return await browser.snapshot(full_page=full_page)


@router.post("/close")
async def close(browser: BrowserManager = Depends(get_browser)) -> dict[str, Any]:
    return await browser.close()


@router.get("/shots/{name}")
def shot(name: str, settings: Settings = Depends(get_settings)) -> FileResponse:
    if not SAFE_SHOT_RE.match(name):
        raise ValueError("非法的截图文件名")
    path = settings.shots_dir / name
    if not path.is_file():
        raise ValueError("截图不存在")
    return FileResponse(
        path,
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )