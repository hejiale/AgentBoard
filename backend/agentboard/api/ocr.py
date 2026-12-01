"""Screenshot OCR diagnosis endpoints."""

from __future__ import annotations

import base64
import binascii
import logging
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from agentboard.api.deps import get_api_index, get_knowledge, get_settings
from agentboard.config import Settings
from agentboard.schemas import OcrDiagnosePayload, OcrSavePayload
from agentboard.services.api_diagnose import (
    diagnose_image,
    diagnose_text,
    resolve_project,
)
from agentboard.services.api_index import ApiIndexStore
from agentboard.services.knowledge import KnowledgeStore
from agentboard.services.ocr import OcrUnavailable

router = APIRouter(prefix="/kb/ocr", tags=["knowledge"])

log = logging.getLogger("agentboard.ocr_api")

MAX_IMAGE_BYTES = 15 * 1024 * 1024
ALLOWED_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


def _save_base64(settings: Settings, payload: OcrDiagnosePayload) -> Path:
    raw = (payload.imageBase64 or "").strip()
    if "," in raw and raw.lower().startswith("data:"):
        raw = raw.split(",", 1)[1]
    try:
        data = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("截图 base64 数据不合法") from exc
    if not data:
        raise ValueError("截图为空")
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError("截图超过 15MB，请压缩后再试")
    suffix = Path(payload.filename or "").suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        suffix = ".png"
    folder = settings.home / "ocr"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"ocr-{uuid.uuid4().hex[:12]}{suffix}"
    path.write_bytes(data)
    return path


def _resolve_image_path(settings: Settings, raw: str) -> Path:
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = (Path.cwd() / path).resolve()
    else:
        path = path.resolve()
    if not path.is_file():
        raise ValueError(f"截图不存在：{path}")
    if path.suffix.lower() not in ALLOWED_SUFFIXES:
        raise ValueError(f"不支持的图片格式：{path.suffix}")
    if path.stat().st_size > MAX_IMAGE_BYTES:
        raise ValueError("截图超过 15MB，请压缩后再试")
    return path


@router.post("/diagnose")
def diagnose(
    payload: OcrDiagnosePayload,
    settings: Settings = Depends(get_settings),
    knowledge: KnowledgeStore = Depends(get_knowledge),
    api_index: ApiIndexStore = Depends(get_api_index),
) -> dict[str, Any]:
    if not (payload.text or payload.imageBase64 or payload.imagePath):
        raise ValueError("请提供截图、OCR 文本或接口路径")
    project = resolve_project(settings, payload.projectId)
    project_id = str(project["id"])

    if payload.text:
        return diagnose_text(
            payload.text,
            project_id,
            settings,
            knowledge,
            api_index,
            engine="text",
        )

    path = (
        _save_base64(settings, payload)
        if payload.imageBase64
        else _resolve_image_path(settings, str(payload.imagePath or ""))
    )
    try:
        return diagnose_image(path, project_id, settings, knowledge, api_index)
    except OcrUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception:
        log.exception("OCR diagnose failed")
        raise


@router.post("/save")
def save_note(
    payload: OcrSavePayload,
    settings: Settings = Depends(get_settings),
    knowledge: KnowledgeStore = Depends(get_knowledge),
) -> dict[str, Any]:
    project = resolve_project(settings, payload.projectId)
    note = knowledge.add_ocr_note(
        str(project["id"]),
        payload.markdown,
        title=payload.title,
        run_id=payload.runId,
    )
    return {"ok": True, "note": note}