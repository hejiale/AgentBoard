"""Stdio MCP server exposing the AgentBoard knowledge base.

Run as ``agentboard-mcp kb`` (or ``python -m agentboard.mcp_kb``).  All tools
are read-only: annotations and error-status changes stay in the AgentBoard UI.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from agentboard.config import Settings
from agentboard.services.api_diagnose import (
    diagnose_image,
    diagnose_text,
    resolve_project,
)
from agentboard.services.api_index import ApiIndexStore
from agentboard.services.evidence import EvidenceService
from agentboard.services.knowledge import KnowledgeStore
from agentboard.services.ocr import OcrUnavailable

log = logging.getLogger("agentboard.mcp_kb")

_settings: Settings | None = None
_knowledge: KnowledgeStore | None = None
_api_index: ApiIndexStore | None = None
_evidence: EvidenceService | None = None


def _stores() -> tuple[Settings, KnowledgeStore, ApiIndexStore]:
    global _settings, _knowledge, _api_index
    if _settings is None:
        _settings = Settings()
    if _knowledge is None:
        _knowledge = KnowledgeStore(_settings)
    if _api_index is None:
        _api_index = ApiIndexStore(_settings)
    return _settings, _knowledge, _api_index


def _project_id(project_id: str | None = None) -> str:
    settings, _, _ = _stores()
    explicit = project_id or os.environ.get("AGENTBOARD_PROJECT_ID") or None
    project = resolve_project(settings, explicit)
    return str(project["id"])


def _evidence_service() -> EvidenceService:
    global _evidence
    if _evidence is None:
        settings, knowledge, _ = _stores()
        _evidence = EvidenceService(settings, knowledge=knowledge)
    return _evidence


def build_server() -> MCPServer:
    server = MCPServer(
        "ab-kb",
        version="0.1.0",
        instructions=(
            "AgentBoard 本地知识库：测试执行记录、错误签名、接口 → 页面索引、"
            "截图 OCR 排障。除 kb_save_note 外只读；需要记录根因/修复时用 kb_save_note。"
        ),
    )

    @server.tool(description="检索知识库片段；返回带 run/step 引用的命中结果。")
    def kb_search(
        query: str,
        projectId: str | None = None,
        sourceType: str | None = None,
        status: str | None = None,
        stepAction: str | None = None,
        runId: str | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        _, knowledge, _ = _stores()
        return knowledge.search(
            query,
            project_id=_project_id(projectId),
            source_type=sourceType,
            status=status,
            step_action=stepAction,
            run_id=runId,
            limit=limit,
        )

    @server.tool(description="按文档 ID 读取正文；可用 startLine/endLine 截取区间。")
    def kb_read(
        documentId: str,
        startLine: int = 1,
        endLine: int | None = None,
    ) -> dict[str, Any]:
        _, knowledge, _ = _stores()
        doc_id = documentId
        if doc_id.startswith("run-"):
            doc_id = f"run:{doc_id}"
        document = knowledge.get_document(doc_id)
        if document is None:
            raise ValueError(f"知识库文档不存在：{documentId}")
        lines = str(document.get("content") or "").splitlines()
        start = max(1, int(startLine or 1))
        end = int(endLine) if endLine else len(lines)
        end = max(start, min(end, len(lines)))
        return {
            "documentId": doc_id,
            "title": document["title"],
            "sourceType": document["sourceType"],
            "status": document["status"],
            "lineStart": start,
            "lineEnd": end,
            "content": "\n".join(lines[start - 1 : end]),
            "chunks": document.get("chunks", []),
        }

    @server.tool(description="返回文档的分块大纲与行号，便于再 kb_read。")
    def kb_outline(documentId: str) -> dict[str, Any]:
        _, knowledge, _ = _stores()
        doc_id = documentId
        if doc_id.startswith("run-"):
            doc_id = f"run:{doc_id}"
        document = knowledge.get_document(doc_id)
        if document is None:
            raise ValueError(f"知识库文档不存在：{documentId}")
        return {
            "documentId": doc_id,
            "title": document["title"],
            "outline": [
                {
                    "ordinal": chunk["ordinal"],
                    "heading": chunk["heading"],
                    "lineStart": chunk["lineStart"],
                    "lineEnd": chunk["lineEnd"],
                }
                for chunk in document.get("chunks", [])
            ],
        }

    @server.tool(description="列出当前项目可用的知识库集合与统计。")
    def kb_sources(projectId: str | None = None) -> dict[str, Any]:
        _, knowledge, _ = _stores()
        project_id = _project_id(projectId)
        collections = [
            item
            for item in knowledge.list_collections()
            if item.get("projectId") == project_id
        ]
        return {
            "projectId": project_id,
            "collections": collections,
            "stats": knowledge.stats(project_id),
        }

    @server.tool(description="读取一次测试执行的完整证据（步骤、异常信号、请求接口、截图）。")
    def kb_run(runId: str) -> dict[str, Any]:
        _, knowledge, _ = _stores()
        doc_id = runId if runId.startswith("run:") else f"run:{runId}"
        document = knowledge.get_document(doc_id)
        if document is None:
            raise ValueError(f"执行记录不在知识库：{runId}")
        return document

    @server.tool(description="按接口路径 / operationId / 完整 URL 反查调用页面与路由。")
    def kb_api_lookup(
        query: str,
        projectId: str | None = None,
        method: str | None = None,
        limit: int = 20,
        withPages: bool = False,
    ) -> dict[str, Any]:
        _, _, api_index = _stores()
        return api_index.lookup(
            _project_id(projectId),
            query,
            method=method,
            limit=limit,
            with_pages=withPages,
        )

    @server.tool(description="根据一次执行记录的错误签名，找其他相似失败。")
    def kb_similar_failures(runId: str, limit: int = 5) -> dict[str, Any]:
        _, knowledge, _ = _stores()
        return {"items": knowledge.similar_failures(runId, limit=limit)}

    @server.tool(description="查询已确认的根因 / 修复；可按错误文本或签名 hash 过滤。")
    def kb_known_fix(
        query: str | None = None,
        signature: str | None = None,
        projectId: str | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        _, knowledge, _ = _stores()
        items = knowledge.list_errors(
            project_id=_project_id(projectId),
            keyword=query,
            limit=limit,
        )
        result = [
            item
            for item in items
            if item.get("rootCause")
            or item.get("fix")
            or item.get("status") == "fixed"
        ]
        if signature:
            result = [item for item in result if item["signature"] == signature]
        return {"items": result}

    @server.tool(description="保存排查报告到知识库（写操作）；可关联一次 run。")
    def kb_save_note(
        markdown: str,
        projectId: str | None = None,
        runId: str | None = None,
        title: str = "截图排查",
        author: str = "api-doctor",
    ) -> dict[str, Any]:
        _, knowledge, _ = _stores()
        note = knowledge.add_ocr_note(
            _project_id(projectId),
            markdown,
            title=title,
            run_id=runId,
            author=author,
        )
        return {"ok": True, "note": note}

    @server.tool(description="对接口报错截图做本地 OCR、反查页面并给出排查建议。")
    def kb_ocr_screenshot(
        imagePath: str,
        projectId: str | None = None,
    ) -> dict[str, Any]:
        settings, knowledge, api_index = _stores()
        path = Path(imagePath).expanduser()
        if not path.is_absolute():
            path = (Path.cwd() / path).resolve()
        if not path.is_file():
            raise ValueError(f"截图不存在：{path}")
        try:
            return diagnose_image(
                path,
                _project_id(projectId),
                settings,
                knowledge,
                api_index,
            )
        except OcrUnavailable as exc:
            raise ValueError(str(exc)) from exc

    @server.tool(description="读取项目的 Evidence Bundle：check_runs、test_runs、最近路由与排查记录。")
    def kb_evidence_bundle(
        projectId: str | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        return _evidence_service().bundle(_project_id(projectId), limit)

    @server.tool(description="对已知的 OCR 文本 / 接口路径做诊断；无需截图。")
    def kb_ocr_text(
        text: str,
        projectId: str | None = None,
    ) -> dict[str, Any]:
        settings, knowledge, api_index = _stores()
        return diagnose_text(
            text,
            _project_id(projectId),
            settings,
            knowledge,
            api_index,
        )

    return server


def main() -> None:
    logging.basicConfig(
        stream=sys.stderr,
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )
    try:
        build_server().run(transport="stdio")
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()