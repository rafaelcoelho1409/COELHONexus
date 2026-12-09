"""Pure YCS Ask evidence identity and transcript record projections."""

from __future__ import annotations

import hashlib
import json
from types import MappingProxyType
from typing import Any

from langchain_core.documents import Document


_SOURCE_ALIASES = MappingProxyType(
    {
        "es": "elasticsearch",
        "elasticsearch": "elasticsearch",
        "qdrant": "qdrant_hybrid",
        "qdrant_hybrid": "qdrant_hybrid",
        "neo4j": "neo4j_graph",
        "neo4j_graph": "neo4j_graph",
    }
)


def _json_default(value: Any) -> Any:
    if isinstance(value, set):
        return sorted(value, key=str)
    return str(value)


def document_to_state(document: Document | dict[str, Any]) -> dict[str, Any]:
    """Project a LangChain document into a JSON-safe graph-state record."""
    if isinstance(document, Document):
        record = {
            "id": document.id,
            "page_content": document.page_content,
            "metadata": document.metadata,
        }
    elif isinstance(document, dict):
        record = document
    else:
        raise TypeError(f"unsupported YCS evidence document: {type(document).__name__}")

    metadata = record.get("metadata")
    serializable = {
        "id": record.get("id"),
        "page_content": str(record.get("page_content") or ""),
        "metadata": metadata if isinstance(metadata, dict) else {},
    }
    return json.loads(
        json.dumps(serializable, ensure_ascii=False, default=_json_default)
    )


def documents_to_state(
    documents: list[Document | dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Project documents for a checkpointed YCS Ask graph state."""
    return [document_to_state(document) for document in documents or []]


def document_from_state(document: Document | dict[str, Any]) -> Document:
    """Rehydrate the JSON-safe document record for retrieval and citation logic."""
    if isinstance(document, Document):
        return document
    if not isinstance(document, dict):
        raise TypeError(f"unsupported YCS evidence state: {type(document).__name__}")

    metadata = document.get("metadata")
    identifier = document.get("id")
    return Document(
        id=str(identifier) if identifier is not None else None,
        page_content=str(document.get("page_content") or ""),
        metadata=metadata if isinstance(metadata, dict) else {},
    )


def documents_from_state(
    documents: list[Document | dict[str, Any]] | None,
) -> list[Document]:
    """Rehydrate checkpointed YCS Ask evidence records as LangChain documents."""
    return [document_from_state(document) for document in documents or []]


def retrieval_sources(document: Any) -> list[str]:
    """Return the retrieval arms that contributed this fused evidence item."""
    metadata = getattr(document, "metadata", None)
    if not isinstance(metadata, dict):
        return []

    raw_sources = metadata.get("matched_sources") or []
    if not isinstance(raw_sources, (list, tuple, set)):
        raw_sources = []
    raw_sources = [*raw_sources, metadata.get("source")]

    sources = {
        _SOURCE_ALIASES.get(str(source or "").casefold(), str(source or "").casefold())
        for source in raw_sources
        if str(source or "").strip()
    }
    return sorted(
        source for source in sources if source not in {"unknown", "youtube_transcript"}
    )


def evidence_id(document: Any) -> str:
    """Return an ID stable for the same transcript passage across graph nodes."""
    metadata = getattr(document, "metadata", None)
    if not isinstance(metadata, dict):
        metadata = {}
    existing = metadata.get("evidence_id")
    if existing:
        return str(existing)

    identity = {
        "video_id": metadata.get("video_id", ""),
        "lang": metadata.get("lang", ""),
        "chunk_index": metadata.get("chunk_index"),
        "source_char_start": metadata.get("source_char_start"),
        "text_sha256": hashlib.sha256(
            str(getattr(document, "page_content", "") or "").encode("utf-8")
        ).hexdigest(),
    }
    encoded = json.dumps(
        identity,
        sort_keys=True,
        ensure_ascii=False,
        default=str,
    )
    return f"ycs_{hashlib.sha256(encoded.encode('utf-8')).hexdigest()[:24]}"


def evidence_record(document: Any) -> dict[str, Any]:
    """Project a transcript passage into the structured YCS Ask evidence shape."""
    metadata = getattr(document, "metadata", None) or {}
    citation = {
        key: str(metadata[key])
        for key in (
            "title",
            "webpage_url",
            "video_id",
            "parent_video_id",
            "channel_id",
            "channel",
            "lang",
            "chunk_index",
            "source_char_start",
            "source_char_end",
        )
        if metadata.get(key) is not None
    }
    return {
        "id": evidence_id(document),
        "text": str(getattr(document, "page_content", "") or ""),
        "source": "youtube_transcript",
        "citation": {
            **citation,
            "matched_sources": retrieval_sources(document),
        },
    }
