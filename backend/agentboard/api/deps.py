"""Shared FastAPI dependencies."""

from __future__ import annotations

from fastapi import Request

from agentboard.config import Settings
from agentboard.services.backup import BackupStore
from agentboard.services.browser import BrowserManager
from agentboard.services.opencode import OpenCodeService


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_opencode(request: Request) -> OpenCodeService:
    return request.app.state.opencode


def get_backups(request: Request) -> BackupStore:
    return request.app.state.backups


def get_browser(request: Request) -> BrowserManager:
    return request.app.state.browser