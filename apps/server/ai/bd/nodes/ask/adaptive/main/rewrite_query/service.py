"""Bounded query rewriting after an unsuccessful evidence search."""

from __future__ import annotations
from ...... import graphs


async def rewrite_queries(
    state: dict,
    _runtime,
) -> dict:
    max_questions = graphs.ask.adaptive.params.MAX_REWRITE_QUERIES
    previous_queries = list(
        dict.fromkeys(
            [
                *(state.get("retrieval_diagnostics") or {}).get("queries", []),
                *(state.get("queries") or []),
            ]
        )
    )
    previous_normalized = {
        " ".join(str(query).split()).casefold() for query in previous_queries
    }
    queries = []
    for value in state.get("retrieval_followup_queries") or []:
        query = " ".join(str(value).split())[:1000].strip()
        if query and query.casefold() not in previous_normalized:
            queries.append(query)
    if not queries and state.get("question"):
        question = " ".join(str(state["question"]).split())
        queries = [f"Relevant passages addressing: {question}"]
        if queries[0].casefold() in previous_normalized:
            queries[0] = f"Additional relevant passages about: {question}"
    return {
        "retrieval_queries": queries[:max_questions],
        "retry_count": 1,
        "retrieval_error": "",
    }
