"""Stable, YCS-owned evidence identities for structured Ask agents."""
from __future__ import annotations

import hashlib
import json
from typing import Any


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
    encoded = json.dumps(identity, sort_keys = True, ensure_ascii = False, default = str)
    value = f"ycs_{hashlib.sha256(encoded.encode('utf-8')).hexdigest()[:24]}"
    metadata["evidence_id"] = value
    return value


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
        "citation": citation,
    }
