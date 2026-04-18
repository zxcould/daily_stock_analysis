# -*- coding: utf-8 -*-
"""
Craft document search endpoints (MCP-backed).

Requires ``CRAFT_MCP_URL`` (Craft workflow MCP link). Semantic search additionally
uses OpenAI-compatible embeddings (see env vars in ``.env.example``).
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query

from api.v1.schemas.craft_search import (
    CraftDocumentSearchBody,
    CraftExactSearchBody,
    CraftSemanticHit,
    CraftSemanticSearchBody,
)
from src.services.craft_search_service import get_craft_mcp_url, get_craft_search_service

logger = logging.getLogger(__name__)

router = APIRouter()


def _svc():
    try:
        return get_craft_search_service()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/craft/status")
async def craft_status() -> Dict[str, Any]:
    """Return whether MCP is configured and basic space info when reachable."""
    url = get_craft_mcp_url()
    if not url:
        return {"configured": False, "message": "CRAFT_MCP_URL is not set"}
    try:
        svc = _svc()
        info = await svc.connection_info()
        return {"configured": True, "connection": info}
    except Exception as exc:  # noqa: BLE001
        logger.exception("craft status failed")
        return {"configured": True, "reachable": False, "error": str(exc)}


@router.get("/craft/folders")
async def craft_folders() -> Any:
    svc = _svc()
    return await svc.folders_list()


@router.get("/craft/documents")
async def craft_documents(
    folder_ids: Optional[List[str]] = Query(None, alias="folderIds"),
    location: Optional[str] = Query(None),
) -> List[Dict[str, Any]]:
    svc = _svc()
    return await svc.documents_list(folder_ids=folder_ids, location=location)


@router.post("/craft/search/exact")
async def craft_search_exact(body: CraftExactSearchBody) -> List[Dict[str, Any]]:
    if not body.query and not body.regexp and not body.regexps:
        raise HTTPException(
            status_code=400,
            detail="Provide query (plain text) and/or regexp / regexps",
        )
    if body.query and (body.regexp or body.regexps):
        raise HTTPException(
            status_code=400,
            detail="Use either query (include) or regexp fields, not both",
        )
    svc = _svc()
    regexps: List[str] | None = None
    include: str | None = None
    if body.regexps:
        regexps = body.regexps
    elif body.regexp:
        regexps = [body.regexp]
    else:
        include = body.query
    try:
        return await svc.documents_search(
            include=include,
            regexps=regexps,
            folder_ids=body.folder_ids,
            location=body.location,
            document_ids=body.document_ids,
            fetch_blocks=body.fetch_blocks,
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("craft exact search failed")
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/craft/search/document/{document_id}")
async def craft_search_in_document(
    document_id: str,
    body: CraftDocumentSearchBody,
) -> Any:
    svc = _svc()
    try:
        return await svc.document_search(
            block_id=document_id,
            pattern=body.pattern,
            case_sensitive=body.case_sensitive,
            fetch_blocks=body.fetch_blocks,
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("craft document_search failed")
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/craft/search/semantic", response_model=List[CraftSemanticHit])
async def craft_search_semantic(body: CraftSemanticSearchBody) -> List[CraftSemanticHit]:
    svc = _svc()
    try:
        rows = await svc.semantic_search(
            body.query.strip(),
            document_ids=body.document_ids,
            folder_ids=body.folder_ids,
            location=body.location,
            top_k=body.top_k,
            max_documents=body.max_documents,
            max_blocks_per_doc=body.max_blocks_per_doc,
            batch_size=body.batch_size,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("craft semantic search failed")
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return [
        CraftSemanticHit(
            document_id=r["documentId"],
            document_title=r.get("documentTitle"),
            block_id=r["blockId"],
            block_type=r.get("blockType"),
            markdown=r["markdown"],
            score=float(r["score"]),
        )
        for r in rows
    ]
