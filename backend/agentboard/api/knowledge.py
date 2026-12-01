"""Knowledge-base endpoints (derived from test-case audit data)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from agentboard.api.deps import get_knowledge
from agentboard.schemas import (
    KBAnnotationPayload,
    KBErrorUpdatePayload,
    KBSyncPayload,
)
from agentboard.services.knowledge import KnowledgeStore

router = APIRouter(prefix="/kb", tags=["knowledge"])


@router.get("/stats")
def stats(
    projectId: str | None = Query(default=None),
    store: KnowledgeStore = Depends(get_knowledge),
) -> dict[str, Any]:
    return {"stats": store.stats(projectId)}


@router.get("/collections")
def collections(store: KnowledgeStore = Depends(get_knowledge)) -> dict[str, Any]:
    items = store.list_collections()
    return {"collections": items, "count": len(items)}


@router.post("/sync")
def sync(
    payload: KBSyncPayload,
    store: KnowledgeStore = Depends(get_knowledge),
) -> dict[str, Any]:
    return store.sync(payload.projectId, full=payload.full)


@router.get("/search")
def search(
    q: str = Query(default="", max_length=2000),
    projectId: str | None = Query(default=None),
    collectionId: str | None = Query(default=None),
    sourceType: str | None = Query(default=None),
    status: str | None = Query(default=None),
    stepAction: str | None = Query(default=None),
    runId: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    store: KnowledgeStore = Depends(get_knowledge),
) -> dict[str, Any]:
    return store.search(
        q,
        project_id=projectId,
        collection_id=collectionId,
        source_type=sourceType,
        status=status,
        step_action=stepAction,
        run_id=runId,
        limit=limit,
    )


@router.get("/documents")
def documents(
    projectId: str | None = Query(default=None),
    sourceType: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    store: KnowledgeStore = Depends(get_knowledge),
) -> dict[str, Any]:
    items = store.list_documents(projectId, sourceType, limit)
    return {"documents": items, "count": len(items)}


@router.get("/documents/{doc_id}")
def document(
    doc_id: str,
    store: KnowledgeStore = Depends(get_knowledge),
) -> dict[str, Any]:
    detail = store.get_document(doc_id)
    if detail is None:
        raise ValueError("知识库文档不存在")
    return {"document": detail}


@router.get("/errors")
def errors(
    projectId: str | None = Query(default=None),
    status: str | None = Query(default=None),
    kind: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=500),
    limit: int = Query(default=100, ge=1, le=300),
    store: KnowledgeStore = Depends(get_knowledge),
) -> dict[str, Any]:
    items = store.list_errors(
        project_id=projectId,
        status=status,
        kind=kind,
        keyword=q,
        limit=limit,
    )
    return {"errors": items, "count": len(items)}


@router.put("/errors/{signature_id}")
def update_error(
    signature_id: int,
    payload: KBErrorUpdatePayload,
    store: KnowledgeStore = Depends(get_knowledge),
) -> dict[str, Any]:
    return {
        "ok": True,
        "error": store.update_error(
            signature_id,
            status=payload.status,
            root_cause=payload.rootCause,
            fix=payload.fix,
            verified_run_id=payload.verifiedRunId,
        ),
    }


@router.get("/annotations")
def annotations(
    runId: str = Query(min_length=1, max_length=120),
    store: KnowledgeStore = Depends(get_knowledge),
) -> dict[str, Any]:
    items = store.list_annotations(runId)
    return {"annotations": items, "count": len(items)}


@router.post("/annotations")
def add_annotation(
    payload: KBAnnotationPayload,
    store: KnowledgeStore = Depends(get_knowledge),
) -> dict[str, Any]:
    return {
        "ok": True,
        "annotation": store.add_annotation(
            payload.runId,
            payload.kind,
            payload.content,
            payload.author,
        ),
    }