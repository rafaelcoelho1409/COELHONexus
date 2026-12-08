"""Fuse Ask's query and source rankings into cited book evidence."""

from __future__ import annotations
import domains
from .. import params

import asyncio
import time
from typing import Any


def _text_key(item: dict[str, Any]) -> str:
    return " ".join(str(item.get("text") or "").split()).casefold()


def _item_key(item: dict[str, Any]) -> str:
    return str(item.get("id") or _text_key(item))


def _separate_prior_evidence(
    evidence: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    book: list[dict[str, Any]] = []
    web: list[dict[str, Any]] = []
    for item in evidence:
        sources = item.get("matched_sources") or []
        if item.get("source") == "external_search" or "external_search" in sources:
            web.append(item)
        else:
            book.append(item)
    return book, web


async def fuse_evidence(state: dict[str, Any]) -> dict[str, Any]:
    """Fuse each facet's internal backends, preserve lanes, then rerank a small head."""
    source_results = {
        source: state.get(f"{source}_results") or [] for source in params.SOURCE_ORDER
    }
    ranked_by_query: dict[str, dict[str, list[dict[str, Any]]]] = {}
    source_status_by_query: dict[str, dict[str, str]] = {}
    source_diagnostics_by_query: dict[str, dict[str, dict[str, Any]]] = {}
    errors: list[str] = []
    total_source_candidates = 0

    for source, results in source_results.items():
        for result in results:
            query = str(result.get("query") or "")
            if not query:
                continue
            status = str(result.get("status") or "unavailable")
            evidence = [
                item
                for item in (result.get("evidence") or [])
                if isinstance(item, dict)
            ]
            total_source_candidates += len(evidence)
            source_status_by_query.setdefault(query, {})[source] = status
            source_diagnostics_by_query.setdefault(query, {})[source] = {
                "status": status,
                "evidence_count": len(evidence),
                "error_type": str(result.get("error_type") or "")[:100],
                "duration_ms": max(0, int(result.get("duration_ms") or 0)),
            }
            ranked_by_query.setdefault(query, {})[source] = evidence
            if result.get("error_type"):
                errors.append(f"{source}: {result['error_type']}")

    previous_diagnostics = state.get("retrieval_diagnostics") or {}
    previous_evidence = [
        item
        for item in (state.get("retrieved_evidence") or [])
        if isinstance(item, dict)
    ]
    previous_book_evidence, previous_web_evidence = _separate_prior_evidence(
        previous_evidence
    )

    query_order = list(
        dict.fromkeys(
            [
                *(previous_diagnostics.get("queries") or []),
                *(state.get("retrieval_queries") or state.get("queries") or []),
            ]
        )
    )
    candidate_limit = min(
        500,
        max(
            params.MAX_MERGED_EVIDENCE,
            total_source_candidates + len(previous_book_evidence),
        ),
    )
    current_query_documents: dict[str, list[dict[str, Any]]] = {}
    for query, source_lists in ranked_by_query.items():
        lists = [
            source_lists[source]
            for source in params.SOURCE_ORDER
            if source_lists.get(source)
        ]
        weights = [
            domains.bd.ingestion.ai.retrieval_index.retrieval.params.RRF_SOURCE_WEIGHTS[
                source
            ]
            for source in params.SOURCE_ORDER
            if source_lists.get(source)
        ]
        current_query_documents[query] = (
            domains.bd.ingestion.ai.retrieval_index.retrieval.service.fuse_evidence(
                lists,
                list_weights=weights,
                limit=candidate_limit,
            )
        )

    # Each facet now gets one vote in the outer fusion, regardless of how many
    # backend calls produced it. This prevents a four-query plan from giving a
    # passage four independent votes per backend.
    book_ranked_lists = list(current_query_documents.values())
    if previous_book_evidence:
        book_ranked_lists.append(previous_book_evidence)
    globally_ranked_book = (
        domains.bd.ingestion.ai.retrieval_index.retrieval.service.fuse_evidence(
            book_ranked_lists,
            limit=candidate_limit,
        )
    )

    # Reserve a small amount of book evidence for each current facet before the
    # cross-encoder reorders the head. This protects multi-part questions from
    # being flattened into one broad-query ranking.
    current_query_order = list(
        dict.fromkeys(state.get("retrieval_queries") or state.get("queries") or [])
    )
    if len(current_query_order) > 1 or previous_book_evidence:
        reserved_texts: set[str] = set()
        for rank in range(params.QUERY_DIVERSITY_DEPTH):
            for query in current_query_order:
                facet = current_query_documents.get(query, [])
                if rank < len(facet):
                    key = _text_key(facet[rank])
                    if key:
                        reserved_texts.add(key)
        diverse = [
            item for item in globally_ranked_book if _text_key(item) in reserved_texts
        ]
        diverse_keys = {_item_key(item) for item in diverse}
        globally_ranked_book = [
            *diverse,
            *(
                item
                for item in globally_ranked_book
                if _item_key(item) not in diverse_keys
            ),
        ]

    web_result = state.get("web_search_result") or {}
    web_query_values = (
        web_result.get("queries") or [] if isinstance(web_result, dict) else []
    )
    web_query = str(
        web_query_values[0]
        if web_query_values
        else state.get("external_search_query") or ""
    ).strip()
    web_status = (
        str(web_result.get("status") or "unavailable")
        if isinstance(web_result, dict)
        else "unavailable"
    )
    current_web_evidence = [
        item
        for item in (
            (web_result.get("evidence") or []) if isinstance(web_result, dict) else []
        )
        if isinstance(item, dict)
    ]
    # Search MCP results stay in an independent lane. Prefer the current/cached
    # node output; only use prior web items if this run has no web result.
    web_ranked = current_web_evidence or previous_web_evidence
    if web_query and web_status != "not_requested":
        source_status_by_query.setdefault(web_query, {})["web_search"] = web_status
        source_diagnostics_by_query.setdefault(web_query, {})["web_search"] = {
            "status": web_status,
            "evidence_count": len(web_ranked),
            "error_type": str(web_result.get("error_type") or "")[:100]
            if isinstance(web_result, dict)
            else "",
            "duration_ms": max(0, int(web_result.get("duration_ms") or 0))
            if isinstance(web_result, dict)
            else 0,
        }
    if isinstance(web_result, dict) and web_result.get("error_type"):
        errors.append(f"web_search: {web_result['error_type']}")

    # At most three web records enter the initial reranker batch. The remaining
    # slots come from book retrieval; any unused headroom is backfilled by the
    # other lane. This prevents either source family from crowding out the other.
    web_head_count = min(params.WEB_EVIDENCE_RESERVE, len(web_ranked))
    book_head_count = min(
        params.RERANK_CANDIDATE_COUNT - web_head_count,
        len(globally_ranked_book),
    )
    candidate_batch = [
        *globally_ranked_book[:book_head_count],
        *web_ranked[:web_head_count],
    ]
    candidate_keys = {_item_key(item) for item in candidate_batch}
    if len(candidate_batch) < params.RERANK_CANDIDATE_COUNT:
        for item in [
            *globally_ranked_book[book_head_count:],
            *web_ranked[web_head_count:],
        ]:
            if _item_key(item) in candidate_keys:
                continue
            candidate_batch.append(item)
            candidate_keys.add(_item_key(item))
            if len(candidate_batch) >= params.RERANK_CANDIDATE_COUNT:
                break

    rerank_status = "skipped"
    rerank_error_type = ""
    rerank_duration_ms = 0
    reranked_batch = candidate_batch
    if not params.RERANK_ENABLED:
        rerank_status = "disabled"
    elif candidate_batch:
        query = str(state.get("question") or "").strip()
        if query:
            rerank_started = time.monotonic()
            try:
                reranked_batch = await asyncio.wait_for(
                    asyncio.to_thread(
                        domains.bd.ingestion.ai.retrieval_index.retrieval.service.rerank_evidence,
                        query,
                        candidate_batch,
                        top_k=len(candidate_batch),
                        char_cap=params.RERANK_DOCUMENT_CHAR_CAP,
                    ),
                    timeout=params.RERANK_TIMEOUT_S,
                )
                rerank_status = "complete"
            except asyncio.CancelledError:
                raise
            except Exception as error:  # noqa: BLE001 — reranking must never remove retrieval evidence.
                rerank_status = "unavailable"
                rerank_error_type = type(error).__name__
            rerank_duration_ms = max(0, int((time.monotonic() - rerank_started) * 1000))

    reranked_keys = {_item_key(item) for item in reranked_batch}
    ordered_evidence = [
        *reranked_batch,
        *(
            item
            for item in globally_ranked_book
            if _item_key(item) not in reranked_keys
        ),
        *(item for item in web_ranked if _item_key(item) not in reranked_keys),
    ]
    # Final identity-level deduplication also protects the merge when a web
    # result repeats a passage that already exists in the selected book index.
    deduplicated: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    for item in ordered_evidence:
        key = _item_key(item)
        if key in seen_keys:
            continue
        deduplicated.append(item)
        seen_keys.add(key)
        if len(deduplicated) >= params.MAX_MERGED_EVIDENCE:
            break
    documents = deduplicated

    previous_sub_results = {
        item.get("sub_question"): item
        for item in (state.get("sub_results") or [])
        if isinstance(item, dict) and item.get("sub_question")
    }
    sub_results = []
    for query in query_order:
        query_evidence = current_query_documents.get(query)
        prior_result = previous_sub_results.get(query, {})
        evidence_preview = (
            "\n\n".join(
                "**{}**\n{}".format(
                    (
                        f"Page {item['citation']['page']} · "
                        f"{item.get('source', 'book source')}"
                        if (item.get("citation") or {}).get("page")
                        else (item.get("citation") or {}).get("title")
                        or item.get("source", "Book source")
                    ),
                    str(item.get("text", ""))[:300],
                )
                for item in (query_evidence or [])[:2]
                if item.get("text")
            )
            if query_evidence is not None
            else str(prior_result.get("evidence_preview") or "")
        ) or "No indexed evidence was returned."
        retrieval_sources = [
            source
            for source in params.SOURCE_ORDER
            if ranked_by_query.get(query, {}).get(source)
        ]
        sub_results.append(
            {
                "sub_question": query,
                "evidence_preview": evidence_preview,
                "retrieval_sources": retrieval_sources,
            }
        )

    cumulative_source_status = dict(state.get("retrieval_source_status") or {})
    cumulative_source_status.update(source_status_by_query)
    cumulative_source_diagnostics = dict(
        previous_diagnostics.get("sources_by_query") or {}
    )
    cumulative_source_diagnostics.update(source_diagnostics_by_query)
    retrieval_sources = sorted(
        {str(item.get("source")) for item in documents if item.get("source")}
    )
    fusion_diagnostics = {
        "algorithm": "facet_source_weighted_rrf_then_flashrank",
        "rrf_k": domains.bd.ingestion.ai.retrieval_index.retrieval.params.RRF_K,
        "source_weights": domains.bd.ingestion.ai.retrieval_index.retrieval.params.RRF_SOURCE_WEIGHTS,
        "query_fusion_count": len(current_query_documents),
        "source_candidate_count": total_source_candidates,
        "book_candidate_count": len(globally_ranked_book),
        "web_candidate_count": len(web_ranked),
        "reranker": {
            "status": rerank_status,
            "candidate_count": len(candidate_batch),
            "duration_ms": rerank_duration_ms,
            "error_type": rerank_error_type,
        },
        "selected_count": len(documents),
        "selected_book_count": sum(
            item.get("source") != "external_search" for item in documents
        ),
        "selected_web_count": sum(
            item.get("source") == "external_search" for item in documents
        ),
    }

    updates = {
        "documents": documents,
        "retrieved_evidence": documents,
        "document_count": len(documents),
        "retrieval_sources": retrieval_sources,
        "retrieval_source_status": cumulative_source_status,
        "retrieval_diagnostics": {
            "queries": query_order,
            "sources_by_query": cumulative_source_diagnostics,
            "fusion": fusion_diagnostics,
        },
        "retrieval_error": "; ".join(errors)[:500],
        "sub_results": sub_results if state.get("mode") == "deep" else [],
    }
    for field in (
        "external_search_status",
        "external_search_provider",
        "external_search_error",
        "external_search_query",
        "external_documents",
        "web_search_result",
    ):
        if field in state:
            updates[field] = state[field]
    return updates
