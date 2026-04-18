# -*- coding: utf-8 -*-
"""Request/response models for Craft document search API."""

from __future__ import annotations

from typing import Any, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class CraftExactSearchBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    query: Optional[str] = Field(None, description="Plain text; maps to Craft include (substring match)")
    regexp: Optional[str] = Field(None, description="Single RE2 pattern (Craft regexps)")
    regexps: Optional[List[str]] = Field(None, description="Multiple RE2 patterns (AND)")
    folder_ids: Optional[List[str]] = Field(None, alias="folderIds")
    location: Optional[str] = None
    document_ids: Optional[List[str]] = Field(
        None,
        alias="documentIds",
        description="Restrict search to these document root block IDs",
    )
    fetch_blocks: bool = Field(True, alias="fetchBlocks")


class CraftDocumentSearchBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    pattern: str = Field(..., description="RE2 pattern")
    case_sensitive: bool = Field(False, alias="caseSensitive")
    fetch_blocks: bool = Field(False, alias="fetchBlocks")


class CraftSemanticSearchBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    query: str = Field(..., min_length=1, max_length=4000)
    folder_ids: Optional[List[str]] = Field(None, alias="folderIds")
    location: Optional[str] = None
    document_ids: Optional[List[str]] = Field(None, alias="documentIds")
    top_k: int = Field(15, ge=1, le=50, alias="topK")
    max_documents: int = Field(80, ge=1, le=500, alias="maxDocuments")
    max_blocks_per_doc: int = Field(120, ge=10, le=500, alias="maxBlocksPerDoc")
    batch_size: int = Field(64, ge=1, le=128, alias="batchSize")


class CraftSemanticHit(BaseModel):
    document_id: str = Field(..., serialization_alias="documentId")
    document_title: Optional[str] = Field(None, serialization_alias="documentTitle")
    block_id: str = Field(..., serialization_alias="blockId")
    block_type: Optional[str] = Field(None, serialization_alias="blockType")
    markdown: str
    score: float

    model_config = ConfigDict(populate_by_name=True, ser_json_by_alias=True)


class CraftErrorResponse(BaseModel):
    error: str
    message: str
    detail: Optional[Any] = None
