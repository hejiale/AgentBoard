"""Shared FastAPI dependencies."""

from __future__ import annotations

from fastapi import Request

from agentboard.config import Settings
from agentboard.services.backup import BackupStore
from agentboard.services.browser import BrowserManager
from agentboard.services.checks import CheckService
from agentboard.services.generation_jobs import GenerationJobStore
from agentboard.services.knowledge import KnowledgeStore
from agentboard.services.opencode import OpenCodeService
from agentboard.services.api_index import ApiIndexStore
from agentboard.services.prompts import PromptStore
from agentboard.services.test_cases import TestCaseStore
from agentboard.services.test_runner import TestCaseRunner


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_opencode(request: Request) -> OpenCodeService:
    return request.app.state.opencode


def get_generation_jobs(request: Request) -> GenerationJobStore:
    return request.app.state.generation_jobs


def get_backups(request: Request) -> BackupStore:
    return request.app.state.backups


def get_browser(request: Request) -> BrowserManager:
    return request.app.state.browser


def get_test_cases(request: Request) -> TestCaseStore:
    return request.app.state.test_cases


def get_knowledge(request: Request) -> KnowledgeStore:
    return request.app.state.knowledge


def get_api_index(request: Request) -> ApiIndexStore:
    return request.app.state.api_index


def get_prompts(request: Request) -> PromptStore:
    return request.app.state.prompts


def get_test_case_runner(request: Request) -> TestCaseRunner:
    return request.app.state.test_case_runner


def get_checks(request: Request) -> CheckService:
    return request.app.state.checks