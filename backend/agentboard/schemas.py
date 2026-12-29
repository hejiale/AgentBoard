"""Request/response models for the local API."""

from __future__ import annotations

import re
from typing import Any, Literal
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
    def _check_scope(self) -> AgentSkillRef:
        if self.scope == "global" and self.projectId:
            raise ValueError("全局 Skill 不能带 projectId")
        if self.scope == "project" and not self.projectId:
            raise ValueError("项目级 Skill 需要 projectId")
        return self


class AgentGeneratePayload(BaseModel):
    id: str | None = Field(default=None, max_length=200)
    description: str = Field(min_length=1, max_length=400)
    scope: Literal["global", "project"] = "global"
    projectId: str | None = None
    mode: Literal["primary", "subagent", "all"] = "primary"
    skills: list[AgentSkillRef] = Field(default_factory=list)
    body: str | None = Field(default=None, max_length=200_000)


class AgentProfile(BaseModel):
    capabilities: list[str] = Field(default_factory=list)
    triggers: list[str] = Field(default_factory=list)
    allowPaths: list[str] = Field(default_factory=list)
    denyPaths: list[str] = Field(default_factory=list)
    owner: str = ""
    version: str = "1.0.0"
    routePriority: int = 0


class AgentPayload(BaseModel):
    id: str
    scope: Literal["global", "project"] = "global"
    projectId: str | None = None
    originalScope: Literal["global", "project"] | None = None
    originalProjectId: str | None = None
    description: str = Field(default="", max_length=400)
    mode: Literal["primary", "subagent", "all"] = "primary"
    model: str | None = None
    color: str | None = None
    steps: int | None = Field(default=None, ge=1, le=200)
    hidden: bool = False
    permissions: list[PermissionRule] = Field(default_factory=list)
    skills: list[AgentSkillRef] | None = None
    profile: AgentProfile | None = None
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


class RoutePreviewPayload(BaseModel):
    text: str = Field(min_length=1, max_length=5000)
    projectId: str | None = None


class RouteFixture(BaseModel):
    text: str = Field(min_length=1, max_length=5000)
    expected: str = Field(min_length=1, max_length=200)


class RouteFixturesPayload(BaseModel):
    fixtures: list[RouteFixture] = Field(min_length=1, max_length=500)


class RouteEvaluatePayload(BaseModel):
    fixtures: list[RouteFixture] | None = Field(default=None, max_length=500)
    projectId: str | None = Field(default=None, max_length=80)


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


class SkillRepairPayload(BaseModel):
    scope: Literal["global", "project"] = "global"
    projectId: str | None = None
    dir: str

    @field_validator("dir")
    @classmethod
    def _check_dir(cls, value: str) -> str:
        value = value.strip()
        if not SKILL_DIR_RE.match(value) or value in {".", ".."}:
            raise ValueError("目录只能包含字母、数字、点、下划线、短横线，且不能以特殊字符开头")
        return value


class SkillRepairAllPayload(BaseModel):
    scope: Literal["global", "project"] | None = None
    projectId: str | None = None


class SkillGeneratePayload(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    descriptionZh: str | None = Field(default=None, max_length=1000)
    body: str | None = Field(default=None, max_length=200_000)


class GlobalExportPayload(BaseModel):
    targets: list[Literal["opencode", "codex"]] = Field(min_length=1, max_length=2)
    overwrite: bool = False

    @field_validator("targets")
    @classmethod
    def _dedupe_targets(
        cls, value: list[Literal["opencode", "codex"]]
    ) -> list[Literal["opencode", "codex"]]:
        result: list[Literal["opencode", "codex"]] = []
        for item in value:
            if item not in result:
                result.append(item)
        return result


class AgentGlobalExportPayload(GlobalExportPayload):
    id: str
    scope: Literal["global", "project"] = "global"
    projectId: str | None = None

    @field_validator("id")
    @classmethod
    def _check_id(cls, value: str) -> str:
        if not AGENT_ID_RE.match(value) or ".." in value or value.startswith("/"):
            raise ValueError("id 只能包含小写字母、数字、-、_、/、.，且不能以 / 开头")
        return value


class SkillGlobalExportPayload(GlobalExportPayload):
    scope: Literal["global", "project"] = "global"
    projectId: str | None = None
    dir: str = Field(min_length=1, max_length=500)

    @field_validator("dir")
    @classmethod
    def _check_dir(cls, value: str) -> str:
        normalized = value.replace("\\", "/").strip().strip("/")
        if not normalized or normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
            raise ValueError("Skill 目录必须是相对路径")
        parts = normalized.split("/")
        if any(part in {"", ".", ".."} for part in parts):
            raise ValueError("Skill 目录不合法")
        if not re.match(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,500}$", normalized):
            raise ValueError("Skill 目录包含不支持的字符")
        return normalized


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


class ProjectSyncPayload(BaseModel):
    projectId: str | None = Field(default=None, max_length=80)
    overwrite: bool = True
    prune: bool = False


class CheckRunPayload(BaseModel):
    preset: str = Field(min_length=1, max_length=100)
    projectId: str | None = Field(default=None, max_length=80)
    timeoutSeconds: int = Field(default=180, ge=10, le=600)


class McpInstallPayload(BaseModel):
    names: list[str] = Field(default_factory=list, max_length=10)


class SettingsPayload(BaseModel):
    projectRoot: str | None = None
    opencodeConfigDir: str | None = None
    generationModel: str | None = Field(default=None, max_length=200)
    dataDir: str | None = Field(default=None, max_length=1000)
    browserPort: int | None = Field(default=None, ge=1024, le=65535)
    viewportWidth: int | None = Field(default=None, ge=320, le=3840)
    viewportHeight: int | None = Field(default=None, ge=240, le=2160)

    @field_validator("generationModel")
    @classmethod
    def _check_generation_model(cls, value: str | None) -> str:
        value = (value or "").strip()
        if value and not MODEL_RE.match(value):
            raise ValueError("generationModel 需要写成 provider/model 或 provider/model#variant")
        return value


class TestCasePayload(BaseModel):
    projectId: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=120)
    url: str = Field(min_length=1, max_length=2000)
    description: str = Field(default="", max_length=10_000)
    steps: str = Field(default="", max_length=20_000)
    username: str = Field(default="", max_length=200)
    password: str | None = Field(default=None, max_length=500)
    tags: str = Field(default="", max_length=200)

    @field_validator("name", "url")
    @classmethod
    def _strip_required(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("不能为空")
        return value


class TestCaseUpdatePayload(TestCasePayload):
    pass


class TestCaseRefinePayload(BaseModel):
    name: str = Field(default="", max_length=120)
    projectId: str | None = Field(default=None, max_length=80)
    url: str = Field(default="", max_length=2000)
    description: str = Field(min_length=1, max_length=10_000)
    steps: str = Field(default="", max_length=20_000)


class KBSyncPayload(BaseModel):
    projectId: str | None = Field(default=None, max_length=80)
    full: bool = False


class ApiIndexConfigPayload(BaseModel):
    projectId: str = Field(min_length=1, max_length=80)
    config: dict[str, Any] = Field(default_factory=dict)


class ApiIndexScanPayload(BaseModel):
    projectId: str = Field(min_length=1, max_length=80)
    config: dict[str, Any] | None = None
    force: bool = True


class OcrDiagnosePayload(BaseModel):
    projectId: str | None = Field(default=None, max_length=80)
    imageBase64: str | None = Field(default=None, max_length=25_000_000)
    imagePath: str | None = Field(default=None, max_length=2000)
    text: str | None = Field(default=None, max_length=50_000)
    filename: str | None = Field(default=None, max_length=200)


class OcrSavePayload(BaseModel):
    projectId: str | None = Field(default=None, max_length=80)
    markdown: str = Field(min_length=1, max_length=100_000)
    title: str = Field(default="截图排查", max_length=200)
    runId: str | None = Field(default=None, max_length=120)


class PromptPayload(BaseModel):
    scope: Literal["global", "project"] = "global"
    projectId: str | None = Field(default=None, max_length=80)
    kind: Literal["snippet", "command"] = "snippet"
    commandId: str | None = Field(default=None, max_length=200)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    body: str = Field(min_length=1, max_length=100_000)
    tags: str = Field(default="", max_length=500)
    meta: dict[str, Any] = Field(default_factory=dict)


class KBErrorUpdatePayload(BaseModel):
    status: Literal["open", "known", "fixed"] | None = None
    rootCause: str | None = Field(default=None, max_length=4000)
    fix: str | None = Field(default=None, max_length=4000)
    verifiedRunId: str | None = Field(default=None, max_length=120)


class KBAnnotationPayload(BaseModel):
    runId: str = Field(min_length=1, max_length=120)
    kind: Literal["root_cause", "fix", "note"] = "note"
    content: str = Field(min_length=1, max_length=10_000)
    author: str = Field(default="human", max_length=40)


class BrowserOpenPayload(BaseModel):
    url: str
    width: int = Field(default=1440, ge=320, le=3840)
    height: int = Field(default=900, ge=240, le=2160)
    fullPage: bool = True
    waitMs: int = Field(default=1200, ge=0, le=15000)


class BrowserScanPayload(BaseModel):
    url: str = Field(min_length=1, max_length=2000)
    projectId: str | None = Field(default=None, max_length=80)
    username: str | None = Field(default=None, max_length=200)
    password: str | None = Field(default=None, max_length=500)
    width: int = Field(default=1440, ge=320, le=3840)
    height: int = Field(default=900, ge=240, le=2160)
    fullPage: bool = True
    waitMs: int = Field(default=1000, ge=0, le=10000)
    maxPages: int = Field(default=30, ge=1, le=200)

    @field_validator("url")
    @classmethod
    def _check_scan_url(cls, value: str) -> str:
        value = value.strip()
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("请填写 http/https 页面地址")
        return value
