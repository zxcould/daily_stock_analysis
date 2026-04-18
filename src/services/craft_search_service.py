# -*- coding: utf-8 -*-
"""
Craft document search: exact (MCP) + semantic (OpenAI-compatible embeddings).

Exact search uses Craft MCP ``documents_search`` / ``document_search``.
Semantic search indexes text-bearing blocks per document via ``blocks_get`` (JSON)
and ranks by cosine similarity of embedding vectors.
"""

from __future__ import annotations

import asyncio
import logging
import math
import os
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import httpx
import numpy as np

from src.config import Config, get_config
from src.services.craft_mcp_client import CraftMcpClient

logger = logging.getLogger(__name__)

_SKIP_BLOCK_TYPES = frozenset(
    {"image", "file", "video", "drawing", "whiteboard", "equation", "line", "page"}
)


def _next_cursor(payload: Any) -> Optional[str]:
    if not isinstance(payload, dict):
        return None
    direct = payload.get("nextCursor")
    if direct:
        return str(direct)
    page = payload.get("pagination") or {}
    nxt = page.get("nextCursor")
    return str(nxt) if nxt else None


def _flatten_blocks_for_index(
    nodes: Sequence[Dict[str, Any]],
    *,
    max_blocks_per_doc: int,
    out: List[Dict[str, Any]],
) -> None:
    """Collect leaf-ish text blocks with non-empty markdown."""
    for node in nodes:
        if not isinstance(node, dict):
            continue
        btype = str(node.get("type") or "")
        bid = str(node.get("id") or "")
        md = node.get("markdown")
        text = md.strip() if isinstance(md, str) else ""
        children = node.get("content")
        child_list = children if isinstance(children, list) else []

        if btype and btype not in _SKIP_BLOCK_TYPES and text and len(out) < max_blocks_per_doc:
            out.append({"id": bid, "type": btype, "markdown": text})

        if child_list and len(out) < max_blocks_per_doc:
            _flatten_blocks_for_index(child_list, max_blocks_per_doc=max_blocks_per_doc, out=out)


def _cosine_sim_matrix(query: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    """query: (d,), matrix: (n, d) -> (n,) cosine similarities."""
    qn = np.linalg.norm(query)
    if qn < 1e-12:
        return np.zeros(matrix.shape[0], dtype=np.float64)
    mn = np.linalg.norm(matrix, axis=1, keepdims=True)
    mn = np.maximum(mn, 1e-12)
    return (matrix @ query) / (mn.flatten() * qn)


@dataclass
class EmbeddingClient:
    api_key: str
    base_url: str
    model: str
    timeout_s: float = 120.0

    async def embed_texts(self, texts: List[str]) -> np.ndarray:
        """Return (n, d) float32 matrix."""
        if not texts:
            return np.zeros((0, 0), dtype=np.float32)
        url = self.base_url.rstrip("/") + "/embeddings"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {"model": self.model, "input": texts}
        async with httpx.AsyncClient(timeout=self.timeout_s) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
        rows = data.get("data") or []
        if len(rows) != len(texts):
            raise RuntimeError("Embeddings API returned unexpected row count")
        rows = sorted(rows, key=lambda r: int(r.get("index", 0)))
        vectors = [r["embedding"] for r in rows]
        return np.asarray(vectors, dtype=np.float64)


def _build_embedding_client(cfg: Config) -> Optional[EmbeddingClient]:
    key = (
        os.getenv("CRAFT_SEARCH_OPENAI_API_KEY", "").strip()
        or os.getenv("AIHUBMIX_KEY", "").strip()
        or os.getenv("OPENAI_API_KEY", "").strip()
    )
    if not key:
        return None
    base = (
        os.getenv("CRAFT_SEARCH_OPENAI_BASE_URL", "").strip()
        or (cfg.openai_base_url or "").strip()
        or "https://api.openai.com/v1"
    )
    if not base.endswith("/v1"):
        base = base.rstrip("/") + "/v1"
    model = os.getenv("CRAFT_SEARCH_EMBEDDING_MODEL", "").strip() or "text-embedding-3-small"
    return EmbeddingClient(api_key=key, base_url=base, model=model)


class CraftSearchService:
    """Orchestrates Craft MCP reads and optional semantic ranking."""

    def __init__(self, mcp_url: str) -> None:
        self._mcp_url = mcp_url
        self._client: Optional[CraftMcpClient] = None

    def _get_client(self) -> CraftMcpClient:
        if self._client is None:
            self._client = CraftMcpClient(self._mcp_url)
        return self._client

    async def connection_info(self) -> Any:
        return await self._get_client().call_tool("connection_info", {})

    async def folders_list(self) -> Any:
        return await self._get_client().call_tool("folders_list", {})

    async def documents_list(
        self,
        *,
        folder_ids: Optional[List[str]] = None,
        location: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        client = self._get_client()
        out_docs: List[Dict[str, Any]] = []
        cursor: Optional[str] = None
        while True:
            args: Dict[str, Any] = {}
            if folder_ids:
                args["folderIds"] = folder_ids
            elif location:
                args["location"] = location
            if cursor:
                args["cursor"] = cursor
            payload = await client.call_tool("documents_list", args)
            if not isinstance(payload, dict):
                break
            docs = payload.get("documents") or []
            for d in docs:
                if isinstance(d, dict):
                    out_docs.append(d)
            nxt = _next_cursor(payload)
            if not nxt:
                break
            cursor = nxt
        return out_docs

    async def documents_search(
        self,
        *,
        include: Optional[str] = None,
        regexps: Optional[List[str]] = None,
        folder_ids: Optional[List[str]] = None,
        location: Optional[str] = None,
        document_ids: Optional[List[str]] = None,
        fetch_blocks: bool = True,
    ) -> List[Dict[str, Any]]:
        client = self._get_client()
        results: List[Dict[str, Any]] = []
        cursor: Optional[str] = None
        while True:
            args: Dict[str, Any] = {"fetchBlocks": fetch_blocks}
            if include:
                args["include"] = include
            if regexps:
                args["regexps"] = regexps
            if document_ids:
                args["documentIds"] = document_ids
            elif folder_ids:
                args["folderIds"] = folder_ids
            elif location:
                args["location"] = location
            if cursor:
                args["cursor"] = cursor
            payload = await client.call_tool("documents_search", args)
            if not isinstance(payload, dict):
                break
            chunk = payload.get("results") or []
            for r in chunk:
                if isinstance(r, dict):
                    results.append(r)
            nxt = _next_cursor(payload)
            if not nxt:
                break
            cursor = nxt
        return results

    async def document_search(
        self,
        *,
        block_id: str,
        pattern: str,
        case_sensitive: bool = False,
        fetch_blocks: bool = False,
    ) -> Any:
        return await self._get_client().call_tool(
            "document_search",
            {
                "blockId": block_id,
                "pattern": pattern,
                "caseSensitive": case_sensitive,
                "fetchBlocks": fetch_blocks,
            },
        )

    async def blocks_get_markdown_tree(self, document_id: str) -> List[Dict[str, Any]]:
        """Return top-level block list (same shape as MCP ``blocks_get`` JSON)."""
        client = self._get_client()
        roots: List[Dict[str, Any]] = []
        cursor: Optional[str] = None
        while True:
            args: Dict[str, Any] = {"id": document_id, "format": "json", "maxDepth": -1}
            if cursor:
                args["cursor"] = cursor
            payload = await client.call_tool("blocks_get", args)
            if not isinstance(payload, dict):
                break
            data = payload.get("data")
            if isinstance(data, list):
                for item in data:
                    if isinstance(item, dict):
                        roots.append(item)
            nxt = _next_cursor(payload)
            if not nxt:
                break
            cursor = nxt
        return roots

    async def semantic_search(
        self,
        query: str,
        *,
        document_ids: Optional[Sequence[str]] = None,
        folder_ids: Optional[Sequence[str]] = None,
        location: Optional[str] = None,
        top_k: int = 15,
        max_documents: int = 80,
        max_blocks_per_doc: int = 120,
        batch_size: int = 64,
    ) -> List[Dict[str, Any]]:
        """Rank blocks by embedding similarity; optionally restrict by folder/location/docs."""
        cfg = get_config()
        emb_client = _build_embedding_client(cfg)
        if emb_client is None:
            raise RuntimeError(
                "Semantic search needs an API key: set CRAFT_SEARCH_OPENAI_API_KEY "
                "or OPENAI_API_KEY (or AIHUBMIX_KEY) and optional CRAFT_SEARCH_OPENAI_BASE_URL."
            )

        doc_meta: Dict[str, str] = {}
        targets: List[str] = []
        if document_ids:
            targets = [str(x) for x in document_ids if x]
        else:
            docs = await self.documents_list(
                folder_ids=list(folder_ids) if folder_ids else None,
                location=location,
            )
            for d in docs[:max_documents]:
                did = str(d.get("id") or "")
                if not did:
                    continue
                targets.append(did)
                title = d.get("title")
                if isinstance(title, str) and title.strip():
                    doc_meta[did] = title.strip()

        if not targets:
            return []

        query_vec = (await emb_client.embed_texts([query.strip()]))[0]

        scored: List[Tuple[float, Dict[str, Any]]] = []
        sem = asyncio.Semaphore(4)

        async def index_one(doc_id: str) -> List[Tuple[float, Dict[str, Any]]]:
            async with sem:
                try:
                    roots = await self.blocks_get_markdown_tree(doc_id)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("blocks_get failed for %s: %s", doc_id, exc)
                    return []
            blocks: List[Dict[str, Any]] = []
            _flatten_blocks_for_index(roots, max_blocks_per_doc=max_blocks_per_doc, out=blocks)
            if not blocks:
                return []
            texts = [b["markdown"][:8000] for b in blocks]
            local_scores: List[Tuple[float, Dict[str, Any]]] = []
            for i in range(0, len(texts), batch_size):
                batch = texts[i : i + batch_size]
                batch_blocks = blocks[i : i + batch_size]
                mat = await emb_client.embed_texts(batch)
                sims = _cosine_sim_matrix(query_vec, mat)
                for j, blk in enumerate(batch_blocks):
                    local_scores.append(
                        (
                            float(sims[j]),
                            {
                                "documentId": doc_id,
                                "documentTitle": doc_meta.get(doc_id),
                                "blockId": blk["id"],
                                "blockType": blk.get("type"),
                                "markdown": blk["markdown"],
                            },
                        )
                    )
            return local_scores

        parts = await asyncio.gather(*(index_one(d) for d in targets))
        for group in parts:
            scored.extend(group)

        scored.sort(key=lambda x: x[0], reverse=True)
        out: List[Dict[str, Any]] = []
        for sim, row in scored[: max(1, top_k)]:
            row["score"] = round(sim, 6)
            out.append(row)
        return out


def get_craft_mcp_url() -> str:
    return os.getenv("CRAFT_MCP_URL", "").strip() or os.getenv("CRAFT_MCP_ENDPOINT", "").strip()


def get_craft_search_service() -> CraftSearchService:
    url = get_craft_mcp_url()
    if not url:
        raise RuntimeError("CRAFT_MCP_URL is not configured")
    return CraftSearchService(url)
