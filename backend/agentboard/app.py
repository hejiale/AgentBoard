"""FastAPI application factory."""

from __future__ import annotations

import logging
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from agentboard import __version__
from agentboard.api import (
    agents,
    api_index,
    browser,
    checks,
    evidence,
    guardrails,
    history,
    impact,
    integrations,
    knowledge,
    ocr,
    projects,
    prompts,
    system,
    test_cases,
)
from agentboard.config import Settings, setup_logging
from agentboard.services.api_index import ApiIndexStore
from agentboard.services.backup import BackupStore
from agentboard.services.browser import BrowserError, BrowserManager
from agentboard.services.checks import CheckService
from agentboard.services.generation_jobs import GenerationJobStore
from agentboard.services.knowledge import KnowledgeStore
from agentboard.services.opencode import GenerationError, OpenCodeNotFound, OpenCodeService
from agentboard.services.prompts import PromptStore
from agentboard.services.test_cases import TestCaseStore
from agentboard.services.test_runner import TestCaseRunner

log = logging.getLogger("agentboard")

TOKEN_EXEMPT = {"/api/session", "/api/health"}
TOKEN_EXEMPT_PREFIXES = ("/api/browser/shots/",)
SCAN_SHOT_PREFIX = "/api/browser/scans/"


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _static_dir() -> Path:
    override = os.environ.get("AGENTBOARD_STATIC")
    if override:
        return Path(override).expanduser().resolve()
    if getattr(sys, "frozen", False):
        bases = [
            Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)),
            Path(sys.executable).parent,
        ]
        for base in bases:
            for relative in (Path("frontend") / "dist", Path("dist")):
                candidate = base / relative
                if candidate.is_dir():
                    return candidate
    return _repo_root() / "frontend" / "dist"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    if settings.home_source != "explicit":
        setup_logging(settings)
    backups = BackupStore(settings)
    opencode = OpenCodeService(settings, backups)
    generation_jobs = GenerationJobStore(opencode)
    opencode.generation_jobs = generation_jobs
    browser_manager = BrowserManager(settings)
    test_case_store = TestCaseStore(settings)
    knowledge_store = KnowledgeStore(settings)
    api_index_store = ApiIndexStore(settings)
    prompt_store = PromptStore(settings)
    check_service = CheckService(settings)
    test_case_runner = TestCaseRunner(
        settings, browser_manager, test_case_store, knowledge_store
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        log.info("AgentBoard %s starting (home=%s)", __version__, settings.home)
        try:
            opencode.ensure_project_state()
        except Exception as exc:  # noqa: BLE001
            log.warning("project store initialisation failed: %s", exc)
        try:
            if knowledge_store.stats()["documents"] == 0:
                knowledge_store.sync()
        except Exception as exc:  # noqa: BLE001
            log.warning("knowledge base initial sync failed: %s", exc)
        yield
        await test_case_runner.shutdown()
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
    app.state.generation_jobs = generation_jobs
    app.state.browser = browser_manager
    app.state.test_cases = test_case_store
    app.state.knowledge = knowledge_store
    app.state.api_index = api_index_store
    app.state.prompts = prompt_store
    app.state.checks = check_service
    app.state.test_case_runner = test_case_runner

    @app.middleware("http")
    async def require_token(request: Request, call_next):
        path = request.url.path
        scan_shot = (
            request.method == "GET"
            and path.startswith(SCAN_SHOT_PREFIX)
            and path.endswith(".png")
        )
        test_artifact = (
            request.method == "GET"
            and path.startswith("/api/test-cases/runs/")
            and "/artifacts/" in path
            and path.endswith(".png")
        )
        if (
            request.method != "OPTIONS"
            and path.startswith("/api/")
            and path not in TOKEN_EXEMPT
            and not path.startswith(TOKEN_EXEMPT_PREFIXES)
            and not scan_shot
            and not test_artifact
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

    @app.exception_handler(GenerationError)
    async def on_generation_error(_: Request, exc: GenerationError) -> JSONResponse:
        return JSONResponse({"detail": str(exc), "log": exc.log}, status_code=400)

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
    app.include_router(test_cases.router, prefix="/api")
    app.include_router(impact.router, prefix="/api")
    app.include_router(checks.router, prefix="/api")
    app.include_router(evidence.router, prefix="/api")
    app.include_router(guardrails.router, prefix="/api")
    app.include_router(integrations.router, prefix="/api")
    app.include_router(knowledge.router, prefix="/api")
    app.include_router(api_index.router, prefix="/api")
    app.include_router(ocr.router, prefix="/api")
    app.include_router(prompts.router, prefix="/api")

    @app.api_route(
        "/api/{full_path:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    )
    def api_not_found(full_path: str) -> JSONResponse:
        return JSONResponse(
            {
                "detail": (
                    f"接口不存在：/api/{full_path}。"
                    "如果刚拉取过代码，请执行 scripts\\rebuild.ps1（源码）或 "
                    "scripts\\build-client.ps1（打包客户端），只重启旧进程不会更新前端产物。"
                )
            },
            status_code=404,
        )

    static_dir = _static_dir()
    if static_dir.is_dir():
        assets = static_dir / "assets"
        if assets.is_dir():
            app.mount("/assets", StaticFiles(directory=assets), name="assets")

        @app.get("/{full_path:path}")
        def spa(full_path: str) -> Response:
            if full_path.startswith("api/"):
                return JSONResponse({"detail": "接口不存在"}, status_code=404)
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