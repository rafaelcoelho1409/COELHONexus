"""YCS transcript query rewrite adapter."""
from __future__ import annotations

import domains


async def rewrite_queries(state: dict, llm, max_queries: int = 4) -> dict:
    """Build bounded Standard/Deep retries from grader follow-up queries."""
    if str(state.get("mode") or "").casefold() not in {"standard", "deep"}:
        return await domains.ycs.ask.rag.standard.nodes.rewrite.node.rewrite_query(
            state, llm
        )
    del llm  # As in BD Ask, evidence gaps provide a more reliable rewrite than a second LLM call.
    max_chars = domains.ycs.ask.retriever.params.MAX_QUERY_CHARS
    previous_queries = [
        state.get("search_query") or "",
        *(state.get("retrieval_queries") or []),
        *(state.get("queries") or []),
    ]
    previous_normalized = {
        " ".join(str(query).split()).casefold()
        for query in previous_queries
    }
    queries: list[str] = []
    for value in state.get("retrieval_followup_queries") or []:
        query = " ".join(str(value).split())[:max_chars].strip()
        if query and query.casefold() not in previous_normalized:
            queries.append(query)
    if not queries and state.get("question"):
        question = " ".join(str(state["question"]).split())
        reasoning = " ".join(str(state.get("grading_reasoning") or "").split())
        detail = f" Focus on this evidence gap: {reasoning}" if reasoning else ""
        query = f"Additional transcript evidence for: {question}{detail}"[:max_chars].strip()
        if query.casefold() in previous_normalized:
            query = f"Further transcript evidence about: {question}"[:max_chars].strip()
        queries = [query]

    queries = list(dict.fromkeys(queries))[:max_queries]
    return {
        "retrieval_queries": queries or [state.get("question", "")],
        "retry_count": int(state.get("retry_count", 0)) + 1,
    }
