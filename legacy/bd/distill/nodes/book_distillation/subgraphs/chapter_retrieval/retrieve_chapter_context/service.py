"""Query the existing BD retrieval MCP tools for one logical source chapter."""
from __future__ import annotations
import ai
import domains
from ....book_retrieval import domain as retrieval_domain

import asyncio
import json
from typing import Any


def _decode_result(value: str, source: str) -> dict[str, Any]:
    try:
        result = json.loads(value)
    except json.JSONDecodeError:
        return {"status": "unavailable", "source": source, "evidence": [], "queries": []}
    if not isinstance(result, dict):
        return {"status": "unavailable", "source": source, "evidence": [], "queries": []}
    return result


async def _retrieve_store(
    source: ai.bd.tools.retrieval.entities.RetrievalSource,
    *,
    book_id: str,
    ingestion_ai_run_id: str,
    page_from: int | None,
    page_to: int | None,
    query: str,
) -> dict[str, Any]:
    session = ai.bd.tools.retrieval.entities.RetrievalSession(
        book_id = book_id,
        run_id = ingestion_ai_run_id,
        source = source,
        page_from = page_from,
        page_to = page_to,
    )
    raw = await ai.bd.tools.retrieval.service.call_source_tool(
        session,
        query,
        source = source,
    )
    return _decode_result(raw, source)


def _bounded_evidence(results: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    ranked_lists = [
        result.get("evidence", [])
        for result in results.values()
        if isinstance(result.get("evidence"), list)
    ]
    fused = retrieval_domain.fuse_ranked_evidence(ranked_lists)
    bounded = []
    for item in fused[:domains.bd.distill.ai.params.CHAPTER_RETRIEVAL_EVIDENCE_MAX_ITEMS]:
        evidence = dict(item)
        evidence["text"] = str(evidence.get("text") or "")[
            :domains.bd.distill.ai.params.CHAPTER_RETRIEVAL_EVIDENCE_MAX_CHARS
        ]
        citation = evidence.get("citation")
        if isinstance(citation, dict):
            evidence["citation"] = {
                key: value
                for key, value in citation.items()
                if key in {"title", "page", "chapter", "section", "source"}
            }
        bounded.append(evidence)
    return bounded


def _spread_sample(values: list[str], limit: int) -> list[str]:
    """Select stable samples across a chapter instead of over-weighting its opening."""
    if len(values) <= limit:
        return values
    if limit <= 1:
        return [values[len(values) // 2]]
    return [values[index * (len(values) - 1) // (limit - 1)] for index in range(limit)]


def _unit_query_text(unit: dict[str, Any]) -> str:
    title = str(unit.get("title") or "")
    claim = str(unit.get("claim") or unit.get("explanation") or "")
    claim_limit = domains.bd.distill.ai.params.CHAPTER_RETRIEVAL_QUERY_CLAIM_MAX_CHARS
    return f"{title}: {claim[:claim_limit]}"


async def retrieve_chapter_context(
    storage: Any,
    state: dict[str, Any],
    dependencies: Any,
) -> dict[str, Any]:
    """Build a bounded topic query and retrieve chapter context through FastMCP tools."""
    chapter_ref = state["chapter_retrieval_ref"]
    page_from = chapter_ref["processed_page_from"]
    page_to = chapter_ref["processed_page_to"]
    if (
        type(page_from) is not int or type(page_to) is not int
        or page_from < 1 or page_to < page_from
    ):
        raise ValueError("chapter retrieval requires a valid processed-page range")
    chapter_refs = chapter_ref["chapter_refs"]
    unit_ids = list(dict.fromkeys(
        unit_id
        for ref in chapter_refs
        for unit_id in ref.get("unit_ids", [])
    ))
    sampled_unit_ids = _spread_sample(
        unit_ids,
        domains.bd.distill.ai.params.CHAPTER_RETRIEVAL_QUERY_UNIT_SAMPLE_SIZE,
    )
    source_by_unit_id = {
        source["learning_unit_id"]: source
        for ref in chapter_refs
        for source in ref.get("unit_sources", [])
        if isinstance(source, dict) and isinstance(source.get("learning_unit_id"), str)
    }
    unit_sources = [
        source_by_unit_id[unit_id]
        for unit_id in sampled_unit_ids
        if unit_id in source_by_unit_id
    ]
    units = await domains.bd.distill.ai.synthesize.service.read_learning_units(
        storage,
        state["book_id"],
        state["run_id"],
        sampled_unit_ids,
        unit_sources,
    )
    query_parts = [
        str(chapter_ref["title"]),
        " / ".join(chapter_ref.get("section_path", [])),
    ]
    query_parts.extend(
        _unit_query_text(unit)
        for unit in units[:domains.bd.distill.ai.params.CHAPTER_RETRIEVAL_QUERY_UNIT_SAMPLE_SIZE]
    )
    query = " ".join(dict.fromkeys(part.strip() for part in query_parts if part.strip()))[
        :domains.bd.distill.ai.params.CHAPTER_RETRIEVAL_QUERY_MAX_CHARS
    ]
    if not query:
        raise ValueError("chapter retrieval requires a non-empty section query")

    async with dependencies.controls.chapter_retrieval_semaphore:
        source_names = ("elasticsearch", "qdrant", "neo4j")
        outcomes = await asyncio.gather(
            *(
                _retrieve_store(
                    source,
                    book_id = dependencies.book_id,
                    ingestion_ai_run_id = dependencies.ingestion_ai_run_id,
                    page_from = page_from,
                    page_to = page_to,
                    query = query,
                )
                for source in source_names
            ),
            return_exceptions = True,
        )
    results: dict[str, dict[str, Any]] = {}
    for source, outcome in zip(source_names, outcomes, strict = True):
        if isinstance(outcome, BaseException):
            if not isinstance(outcome, Exception):
                raise outcome
            results[source] = {
                "status": "unavailable",
                "source": source,
                "evidence": [],
                "queries": [query],
                "error_type": type(outcome).__name__,
            }
        else:
            results[source] = outcome
    source_queries = {}
    for source, result in results.items():
        queries = result.get("queries")
        if not isinstance(queries, list):
            query_value = result.get("query")
            queries = [query_value] if isinstance(query_value, str) and query_value else []
        source_queries[source] = [str(item)[:400] for item in queries[:2]]
    return {
        "retrieval_id": chapter_ref["retrieval_id"],
        "chapter_ids": [ref["chapter_id"] for ref in chapter_refs],
        "query": query,
        "evidence": _bounded_evidence(results),
        "source_status": {
            source: str(result.get("status") or "unavailable")
            for source, result in results.items()
        },
        "source_queries": source_queries,
    }
