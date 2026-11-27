"""FastAPI application factory."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from agentboard import __version__
from agentboard.api import agents, browser, history, projects, system
from agentboard.config import Settings
from agentboard.services.backup import BackupStore
from agentboard.services.browser import BrowserError, BrowserManager
from agentboard.services.opencode import OpenCodeNotFound, OpenCodeService

log = logging.getLogger("agentboard")

TOKEN_EXEMPT = {"/api/session", "/api/health"}
TOKEN_EXEMPT_PREFIXES = ("/api/browser/shots/",)


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _static_dir() -> Path:
    override = os.environ.get("AGENTBOARD_STATIC")
    if override:
        return Path(override).expanduser().resolve()
    return _repo_root() / "frontend" / "dist"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    backups = BackupStore(settings)
    opencode = OpenCodeService(settings, backups)
    browser_manager = BrowserManager(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        log.info("AgentBoard %s starting (home=%s)", __version__, settings.home)
        try:
            opencode.ensure_project_state()
        except Exception as exc:  # noqa: BLE001
            log.warning("project store initialisation failed: %s", exc)
        yield
        await browser_manager.shutdown()

    app = FastAPI(
        title="AgentBoard",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.backups = backups
    app.state.opencode = opencode
    app.state.browser = browser_manager

    @app.middleware("http")
    async def require_token(request: Request, call_next):
        path = request.url.path
        if (
            request.method != "OPTIONS"
            and path.startswith("/api/")
            and path not in TOKEN_EXEMPT
            and not path.startswith(TOKEN_EXEMPT_PREFIXES)
        ):
            token = request.headers.get("x-agentboard-token") or request.query_params.get("token")
            if token != settings.token:
                return JSONResponse(
                    {"detail": "unauthorized: missing or invalid AgentBoard token"},
                    status_code=401,
                )
        return await call_next(request)

    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"^https?://(127\.0\.0\.1|localhost)(:\d+)?$",
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["*"],
    )

    @app.exception_handler(ValueError)
    async def on_value_error(_: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=400)

    @app.exception_handler(BrowserError)
    async def on_browser_error(_: Request, exc: BrowserError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=502)

    @app.exception_handler(OpenCodeNotFound)
    async def on_opencode_missing(_: Request, exc: OpenCodeNotFound) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=503)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    app.include_router(system.router, prefix="/api")
    app.include_router(projects.router, prefix="/api")
    app.include_router(agents.router, prefix="/api")
    app.include_router(history.router, prefix="/api")
    app.include_router(browser.router, prefix="/api")

    static_dir = _static_dir()
    if static_dir.is_dir():
        assets = static_dir / "assets"
        if assets.is_dir():
            app.mount("/assets", StaticFiles(directory=assets), name="assets")

        @app.get("/{full_path:path}")
        def spa(full_path: str) -> FileResponse:
            if full_path.startswith("api/"):
                raise ValueError("not found")
            candidate = (static_dir / full_path).resolve()
            if (
                full_path
                and candidate.is_file()
                and static_dir.resolve() in candidate.parents
            ):
                return FileResponse(candidate)
            return FileResponse(
                static_dir / "index.html",
                headers={"Cache-Control": "no-store, must-revalidate"},
            )

    return app