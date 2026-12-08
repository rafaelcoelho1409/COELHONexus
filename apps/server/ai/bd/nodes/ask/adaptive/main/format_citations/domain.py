"""Pure answer and citation formatting rules for BD Ask."""

from __future__ import annotations
from . import patterns

import re


def format_citations(state: dict) -> dict:
    documents = state.get("documents") or []
    requested = set(state.get("evidence_ids") or [])
    selected = [
        item
        for item in documents
        if state.get("grounded") is True and item.get("id") in requested
    ]
    citations = []
    seen = set()
    for item in selected:
        citation = item.get("citation") or {}
        key = (
            citation.get("book_id"),
            citation.get("page"),
            citation.get("title"),
            citation.get("source"),
        )
        if key not in seen:
            seen.add(key)
            citations.append(citation)

    citation_by_evidence_id = {
        str(item.get("id")): item.get("citation") or {}
        for item in selected
        if item.get("id")
    }

    def render_evidence_ids(match: re.Match[str]) -> str:
        markers = []
        raw_ids = match.group("parenthesized") or match.group("bracketed") or ""
        for evidence_id in (part.strip() for part in raw_ids.split(",")):
            citation = citation_by_evidence_id.get(evidence_id)
            if citation is None:
                continue
            page = citation.get("page")
            marker = (
                f"[Page: {page}]"
                if type(page) is int and page > 0
                else f"[Source: {citation.get('title')}]"
                if citation.get("title")
                else ""
            )
            if marker and marker not in markers:
                markers.append(marker)
        return f" {' '.join(markers)}" if markers else ""

    answer = patterns.INLINE_CITATION_RE.sub("", str(state.get("generation", "")))
    answer = patterns.INLINE_EVIDENCE_IDS_RE.sub(render_evidence_ids, answer).strip()
    if state.get("grounded") is True and citations:
        if state.get("retrieval_coverage") in {"partial", "insufficient"}:
            answer += (
                "\n\nThe retrieved evidence covers only part of this question; "
                "these supported points are representative, not exhaustive."
            )
        elif state.get("retrieval_coverage") == "unknown" or state.get(
            "grading_error_type"
        ):
            answer += (
                "\n\nThe answer claims were checked against their cited passages, "
                "but evidence coverage could not be assessed, so this summary may be incomplete."
            )
    return {
        "generation": answer,
        "citations": citations,
        "evidence_ids": [item.get("id") for item in selected],
    }
