# -*- coding: utf-8 -*-
"""
Minimal async JSON-RPC client for Craft's HTTP+SSE MCP endpoint.

Used by the Craft document search API; keeps protocol details out of route handlers.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

import httpx

logger = logging.getLogger(__name__)


def _parse_sse_messages(body: str) -> List[Dict[str, Any]]:
    messages: List[Dict[str, Any]] = []
    current_data: Optional[str] = None
    for raw_line in body.splitlines():
        line = raw_line.strip("\r")
        if not line:
            if current_data is not None:
                try:
                    messages.append(json.loads(current_data))
                except json.JSONDecodeError:
                    logger.debug("Skipping non-JSON SSE data line")
                current_data = None
            continue
        if line.startswith("data:"):
            current_data = line[5:].lstrip()
    if current_data is not None:
        try:
            messages.append(json.loads(current_data))
        except json.JSONDecodeError:
            logger.debug("Trailing non-JSON SSE data skipped")
    return messages


class CraftMcpClient:
    """Call Craft MCP tools over HTTPS (JSON-RPC 2.0 + SSE)."""

    def __init__(self, endpoint_url: str, timeout_s: float = 120.0) -> None:
        self._url = endpoint_url.rstrip("/")
        self._timeout = timeout_s
        self._headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        self._initialized = False
        self._req_id = 0

    def _next_id(self) -> int:
        self._req_id += 1
        return self._req_id

    async def _post(self, payload: Dict[str, Any]) -> str:
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(self._url, headers=self._headers, json=payload)
            resp.raise_for_status()
            return resp.text

    async def _ensure_initialized(self) -> None:
        if self._initialized:
            return
        init_id = self._next_id()
        init_body = {
            "jsonrpc": "2.0",
            "id": init_id,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "dsa-craft-search", "version": "1.0.0"},
            },
        }
        text = await self._post(init_body)
        for msg in _parse_sse_messages(text):
            if msg.get("id") == init_id:
                if "error" in msg:
                    raise RuntimeError(msg["error"].get("message", str(msg["error"])))
                break
        await self._post(
            {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}}
        )
        self._initialized = True

    async def call_tool(self, name: str, arguments: Optional[Dict[str, Any]] = None) -> Any:
        await self._ensure_initialized()
        req_id = self._next_id()
        body = {
            "jsonrpc": "2.0",
            "id": req_id,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments or {}},
        }
        text = await self._post(body)
        for msg in _parse_sse_messages(text):
            if msg.get("id") != req_id:
                continue
            if "error" in msg:
                err = msg["error"]
                raise RuntimeError(err.get("message", str(err)))
            result = msg.get("result") or {}
            structured = result.get("structuredContent")
            if structured is not None:
                return structured
            content = result.get("content") or []
            for part in content:
                if isinstance(part, dict) and part.get("type") == "text":
                    raw = part.get("text")
                    if isinstance(raw, str):
                        try:
                            return json.loads(raw)
                        except json.JSONDecodeError:
                            return raw
            return result
        raise RuntimeError("MCP response missing result for request id")
