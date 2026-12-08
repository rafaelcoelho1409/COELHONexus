"""Normalize and format results returned by the YCS web-search provider."""

from __future__ import annotations
from . import params

import json
from typing import Any
from urllib.parse import urlsplit


def extract_result_items(raw: Any) -> list[dict[str, Any]]:
    """Normalize MCP text blocks and provider payloads into result dictionaries."""
    if not raw:
        return []
    if isinstance(raw, list) and raw and isinstance(raw[0], dict) and "text" in raw[0]:
        texts = [block.get("text", "") for block in raw if isinstance(block, dict)]
        raw = "\n".join(text for text in texts if text)
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:  # noqa: BLE001 - tolerate unstructured MCP responses.
            return [{"excerpts": [raw]}] if raw.strip() else []
    if isinstance(raw, dict):
        raw = raw.get("results") or raw.get("data") or [raw]
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict)]
    return [{"excerpts": [str(raw)]}]


def format_web_search_results(raw: Any) -> str:
    """Render bounded result excerpts for the YCS Ask evidence context."""
    parts: list[str] = []
    for item in extract_result_items(raw)[: params.MAX_RESULTS]:
        title = item.get("title") or item.get("name") or ""
        url = item.get("url") or item.get("link") or ""
        excerpts = item.get("excerpts")
        if isinstance(excerpts, list):
            excerpt = " ".join(str(value) for value in excerpts if value)
        else:
            excerpt = str(
                item.get("excerpt")
                or item.get("snippet")
                or item.get("content")
                or item.get("text")
                or excerpts
                or ""
            )
        excerpt = excerpt[: params.EXCERPT_CHAR_CAP]
        header = f"[{title}]({url})" if (title or url) else ""
        block = f"{header}\n{excerpt}".strip()
        if block:
            parts.append(block)
    return "\n\n---\n\n".join(parts)


def format_web_search_citations(raw: Any) -> list[dict[str, str]]:
    """Project safe, linkable external results into the YCS source-card shape."""
    citations: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    for item in extract_result_items(raw)[: params.MAX_RESULTS]:
        title = str(item.get("title") or item.get("name") or "").strip()
        url = str(item.get("url") or item.get("link") or "").strip()
        try:
            parsed_url = urlsplit(url)
        except ValueError:
            continue
        if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
            continue
        if url in seen_urls:
            continue
        seen_urls.add(url)
        excerpts = item.get("excerpts")
        if isinstance(excerpts, list):
            snippet = " ".join(str(value) for value in excerpts if value)
        else:
            snippet = str(
                item.get("excerpt")
                or item.get("snippet")
                or item.get("content")
                or item.get("text")
                or excerpts
                or ""
            )
        snippet = " ".join(snippet.split())[: params.EXCERPT_CHAR_CAP]
        if not title and not snippet:
            continue
        citations.append(
            {
                "title": title or parsed_url.netloc,
                "url": url,
                "video_id": "",
                "channel": "",
                "snippet": snippet,
                "source": "web_search",
            }
        )
    return citations
