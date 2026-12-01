"""Fuse Ask's query and source rankings into cited book evidence."""
from __future__ import annotations
import domains
from .. import params

from typing import Any


def fuse_evidence(state: dict[str, Any]) -> dict[str, Any]:
    """Preserve per-query statuses and fuse evidence without raw-score comparison."""
    source_results = {
        source: state.get(f"{source}_results") or []
        for source in ("elasticsearch", "qdrant", "neo4j")
    }
    ranked_by_query: dict[str, list[list[dict[str, Any]]]] = {}
    all_ranked_lists: list[list[dict[str, Any]]] = []
    source_status_by_query: dict[str, dict[str, str]] = {}
    source_diagnostics_by_query: dict[str, dict[str, dict[str, Any]]] = {}
    errors: list[str] = []

    for source, results in source_results.items():
        for result in results:
            query = str(result.get("query") or "")
            if not query:
                continue
            source_status_by_query.setdefault(query, {})[source] = str(
                result.get("status") or "unavailable"
            )
            evidence = result.get("evidence") or []
            source_diagnostics_by_query.setdefault(query, {})[source] = {
                "status": str(result.get("status") or "unavailable"),
                "evidence_count": len(evidence),
                "error_type": str(result.get("error_type") or "")[:100],
                "duration_ms": max(0, int(result.get("duration_ms") or 0)),
            }
            ranked_by_query.setdefault(query, []).append(evidence)
            all_ranked_lists.append(evidence)
            error_type = result.get("error_type")
            if error_type:
                errors.append(f"{source}: {error_type}")

    web_result = state.get("web_search_result") or {}
    if isinstance(web_result, dict):
        web_query_values = web_result.get("queries") or []
        web_query = str(
            web_query_values[0] if web_query_values
            else state.get("external_search_query") or ""
        ).strip()
        web_status = str(web_result.get("status") or "unavailable")
        web_evidence = web_result.get("evidence") or []
        if web_query and web_status != "not_requested":
            source_status_by_query.setdefault(web_query, {})["web_search"] = web_status
            ranked_by_query.setdefault(web_query, []).append(web_evidence)
            source_diagnostics_by_query.setdefault(web_query, {})["web_search"] = {
                "status": web_status,
                "evidence_count": len(web_evidence),
                "error_type": str(web_result.get("error_type") or "")[:100],
                "duration_ms": max(0, int(web_result.get("duration_ms") or 0)),
            }
        if web_evidence:
            all_ranked_lists.append(web_evidence)
        if web_result.get("error_type"):
            errors.append(f"web_search: {web_result['error_type']}")

    current_query_order = list(dict.fromkeys(state.get("retrieval_queries") or state.get("queries") or []))
    previous_diagnostics = state.get("retrieval_diagnostics") or {}
    query_order = list(dict.fromkeys([
        *(previous_diagnostics.get("queries") or []),
        *current_query_order,
    ]))
    current_query_documents = {
        query: domains.bd.rag.ai.retrieval.service.fuse_evidence(
            ranked_by_query.get(query, [])
        )
        for query in current_query_order
    }
    previous_evidence = state.get("retrieved_evidence") or []
    candidate_limit = max(
        params.MAX_MERGED_EVIDENCE,
        sum(len(ranked) for ranked in all_ranked_lists) + len(previous_evidence),
    )
    globally_ranked = domains.bd.rag.ai.retrieval.service.fuse_evidence(
        all_ranked_lists,
        limit = candidate_limit,
    )
    if previous_evidence:
        globally_ranked = domains.bd.rag.ai.retrieval.service.fuse_evidence(
            [previous_evidence, globally_ranked],
            limit = candidate_limit,
        )
    if len(current_query_order) > 1 or previous_evidence:
        def text_key(item: dict[str, Any]) -> str:
            return " ".join(str(item.get("text") or "").split()).casefold()

        reserved_texts: set[str] = set()
        for rank in range(params.QUERY_DIVERSITY_DEPTH):
            for query in current_query_order:
                ranked_query_evidence = current_query_documents.get(query, [])
                if rank < len(ranked_query_evidence):
                    key = text_key(ranked_query_evidence[rank])
                    if key:
                        reserved_texts.add(key)
        diverse = [item for item in globally_ranked if text_key(item) in reserved_texts]
        diverse_texts = {text_key(item) for item in diverse}
        documents = [
            *diverse,
            *(item for item in globally_ranked if text_key(item) not in diverse_texts),
        ][:params.MAX_MERGED_EVIDENCE]
    else:
        documents = globally_ranked[:params.MAX_MERGED_EVIDENCE]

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
                for item in query_evidence[:2]
                if item.get("text")
            )
            if query_evidence is not None
            else str(prior_result.get("evidence_preview") or "")
        ) or "No indexed evidence was returned."
        sub_results.append({"sub_question": query, "evidence_preview": evidence_preview})

    cumulative_source_status = dict(state.get("retrieval_source_status") or {})
    cumulative_source_status.update(source_status_by_query)
    cumulative_source_diagnostics = dict(previous_diagnostics.get("sources_by_query") or {})
    cumulative_source_diagnostics.update(source_diagnostics_by_query)

    updates = {
        "documents": documents,
        "retrieved_evidence": documents,
        "document_count": len(documents),
        "retrieval_sources": sorted({str(item.get("source")) for item in documents if item.get("source")}),
        "retrieval_source_status": cumulative_source_status,
        "retrieval_diagnostics": {
            "queries": query_order,
            "sources_by_query": cumulative_source_diagnostics,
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
