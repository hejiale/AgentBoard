"""Request/response models for the local API."""

from __future__ import annotations

import re
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator, model_validator

AGENT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._/-]*$")
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
MODEL_RE = re.compile(r"^[A-Za-z0-9._@/-]+(/[A-Za-z0-9._@/-]+)(#[A-Za-z0-9._-]+)?$")
SKILL_DIR_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


class PermissionRule(BaseModel):
    action: str = Field(min_length=1, max_length=64)
    resource: str = "*"
    effect: Literal["allow", "ask", "deny"] = "allow"


class AgentSkillRef(BaseModel):
    scope: Literal["global", "project"] = "global"
    projectId: str | None = None
    dir: str = Field(min_length=1, max_length=500)

    @field_validator("dir")
    @classmethod
    def _check_dir(cls, value: str) -> str:
        normalized = value.replace("\\", "/").strip()
        if not normalized or normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
            raise ValueError("Skill 目录必须是相对路径")
        parts = normalized.strip("/").split("/")
        if any(part in {"", ".", ".."} for part in parts):
            raise ValueError("Skill 目录不合法")
        return "/".join(parts)

    @model_validator(mode="after")
    def _check_scope(self) -> "AgentSkillRef":
        if self.scope == "global" and self.projectId:
            raise ValueError("全局 Skill 不能带 projectId")
        if self.scope == "project" and not self.projectId:
            raise ValueError("项目级 Skill 需要 projectId")
        return self


class AgentPayload(BaseModel):
    id: str
    scope: Literal["global", "project"] = "global"
    projectId: str | None = None
    description: str = Field(default="", max_length=400)
    mode: Literal["primary", "subagent", "all"] = "primary"
    model: str | None = None
    color: str | None = None
    steps: int | None = Field(default=None, ge=1, le=200)
    hidden: bool = False
    permissions: list[PermissionRule] = Field(default_factory=list)
    skills: list[AgentSkillRef] | None = None
    body: str = Field(min_length=1)

    @field_validator("id")
    @classmethod
    def _check_id(cls, value: str) -> str:
        if not AGENT_ID_RE.match(value) or ".." in value or value.startswith("/"):
            raise ValueError("id 只能包含小写字母、数字、-、_、/、.，且不能以 / 开头")
        return value

    @field_validator("model")
    @classmethod
    def _check_model(cls, value: str | None) -> str | None:
        if value and not MODEL_RE.match(value):
            raise ValueError("model 需要写成 provider/model 或 provider/model#variant")
        return value

    @field_validator("color")
    @classmethod
    def _check_color(cls, value: str | None) -> str | None:
        if value and not COLOR_RE.match(value):
            raise ValueError("color 需要是 #rrggbb")
        return value


class AgentPreview(AgentPayload):
    body: str = ""


class SkillPayload(BaseModel):
    dir: str
    name: str | None = Field(default=None, max_length=120)
    description: str = Field(default="", max_length=1000)
    descriptionZh: str | None = Field(default=None, max_length=1000)
    body: str = Field(min_length=1, max_length=200_000)
    scope: Literal["global", "project"] = "global"
    projectId: str | None = None

    @field_validator("dir")
    @classmethod
    def _check_dir(cls, value: str) -> str:
        value = value.strip()
        if not SKILL_DIR_RE.match(value) or value in {".", ".."}:
            raise ValueError("目录只能包含字母、数字、点、下划线、短横线，且不能以特殊字符开头")
        return value


class SkillUpdatePayload(BaseModel):
    scope: Literal["global", "project"] = "global"
    projectId: str | None = None
    dir: str
    name: str | None = Field(default=None, max_length=120)
    description: str = Field(default="", max_length=1000)
    descriptionZh: str | None = Field(default=None, max_length=1000)
    body: str = Field(min_length=1, max_length=200_000)

    @field_validator("dir")
    @classmethod
    def _check_dir(cls, value: str) -> str:
        value = value.strip()
        if not SKILL_DIR_RE.match(value) or value in {".", ".."}:
            raise ValueError("目录只能包含字母、数字、点、下划线、短横线，且不能以特殊字符开头")
        return value


class SkillGeneratePayload(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    descriptionZh: str | None = Field(default=None, max_length=1000)
    body: str | None = Field(default=None, max_length=200_000)


class SkillImportPayload(BaseModel):
    url: str = Field(min_length=8, max_length=2000)
    scope: Literal["global", "project"] = "global"
    projectId: str | None = None
    subpath: str | None = Field(default=None, max_length=500)
    dir: str | None = Field(default=None, max_length=64)
    descriptionZh: str | None = Field(default=None, max_length=1000)

    @field_validator("url")
    @classmethod
    def _check_url(cls, value: str) -> str:
        parsed = urlsplit(value.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("请填写 http/https 远程地址")
        return value.strip()

    @field_validator("subpath")
    @classmethod
    def _check_subpath(cls, value: str | None) -> str | None:
        if not value:
            return None
        normalized = value.replace("\\", "/").strip().strip("/")
        if not normalized:
            return None
        if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
            raise ValueError("子目录必须是相对路径")
        if any(part == ".." for part in normalized.split("/")):
            raise ValueError("子目录不能包含 ..")
        return normalized

    @field_validator("dir")
    @classmethod
    def _check_optional_dir(cls, value: str | None) -> str | None:
        if not value:
            return None
        value = value.strip()
        if not SKILL_DIR_RE.match(value) or value in {".", ".."}:
            raise ValueError("目录只能包含字母、数字、点、下划线、短横线，且不能以特殊字符开头")
        return value


class ProjectPayload(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    path: str = Field(min_length=1, max_length=1000)


class ProjectUpdatePayload(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    path: str | None = Field(default=None, max_length=1000)


class ActiveProjectPayload(BaseModel):
    projectId: str = Field(min_length=1, max_length=80)


class SettingsPayload(BaseModel):
    projectRoot: str | None = None
    opencodeConfigDir: str | None = None
    browserPort: int | None = Field(default=None, ge=1024, le=65535)
    viewportWidth: int | None = Field(default=None, ge=320, le=3840)
    viewportHeight: int | None = Field(default=None, ge=240, le=2160)


class BrowserOpenPayload(BaseModel):
    url: str
    width: int = Field(default=1440, ge=320, le=3840)
    height: int = Field(default=900, ge=240, le=2160)
    fullPage: bool = True
    waitMs: int = Field(default=1200, ge=0, le=15000)