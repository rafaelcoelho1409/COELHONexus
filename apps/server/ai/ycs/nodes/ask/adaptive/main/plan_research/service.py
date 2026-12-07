"""Plan YCS transcript searches using the same mode budgets as BD Ask."""
from __future__ import annotations
import domains
from . import params

import re


def _unscoped_theme_request(question: str) -> bool:
    """Recognize broad theme questions with no topical or analytical scope."""
    if not domains.ycs.ask.retriever.service.asks_for_corpus_wide_coverage(question):
        return False
    normalized = re.sub(r"[^\w]+", " ", question.casefold(), flags=re.UNICODE)
    terms = set(normalized.split())
    return not terms - params.UNSCOPED_THEME_TERMS


def _requested_scope_facets(candidates: list[str], question: str) -> list[str]:
    """Drop Deep facets that require metadata or dimensions the user did not ask for."""
    normalized_question = question.casefold()
    asks_temporal = any(
        term in normalized_question for term in params.TEMPORAL_REQUEST_TERMS
    )
    asks_audience = any(
        term in normalized_question for term in params.AUDIENCE_FACET_TERMS
    )
    kept: list[str] = []
    for candidate in candidates:
        normalized_candidate = candidate.casefold()
        has_unrequested_time_scope = any(
            term in normalized_candidate for term in params.TEMPORAL_FACET_TERMS
        )
        has_unrequested_audience_scope = any(
            term in normalized_candidate for term in params.AUDIENCE_FACET_TERMS
        )
        if not asks_temporal and has_unrequested_time_scope:
            continue
        if not asks_audience and has_unrequested_audience_scope:
            continue
        kept.append(candidate)
    return kept


def _requests_external_information(question: str) -> bool:
    """Recognize explicit web-search and freshness requests in YCS Ask."""
    normalized = re.sub(r"[^a-z0-9]+", " ", question.casefold()).strip()
    words = set(normalized.split())
    freshness = {
        "latest", "current", "currently", "recent", "recently", "today", "now",
        "newest", "breaking", "news",
    }
    phrases = (
        "up to date", "as of", "this year", "this month", "what s new",
        "search the web", "search web", "search online", "search the internet",
        "search internet", "look online", "look it up online", "find online",
        "check online", "browse online", "research online", "web search",
        "internet search", "online search", "web sources", "internet sources",
        "on the web", "on the internet", "use web search", "use the web",
        "use the internet", "outside the videos", "beyond the videos",
        "outside sources", "other sources", "compare with", "compare against",
    )
    explicit_search = re.search(
        r"\b(?:search(?:ing)?|look(?:ing)?|find|check|browse|research)\b"
        r".{0,48}\b(?:web|internet|online)\b",
        normalized,
    )
    return bool(words & freshness) or explicit_search is not None or any(
        phrase in normalized for phrase in phrases
    )


def _unique_queries(values: list[str], *, limit: int) -> list[str]:
    queries: list[str] = []
    seen: set[str] = set()
    max_query_chars = domains.ycs.ask.retriever.params.MAX_QUERY_CHARS
    for value in values:
        query = str(value or "").strip()[:max_query_chars]
        key = query.casefold()
        if query and key not in seen:
            seen.add(key)
            queries.append(query)
        if len(queries) >= limit:
            break
    return queries


async def plan_research(state: dict, llm) -> dict:
    """Build bounded mode-specific search queries from YCS classification.

    The classifier already resolves YCS-specific conversation intent, channel
    scope, and Deep facets. This node applies BD Ask's query budget: one query
    for Fast, two for Standard, and the original plus planned facets for Deep.
    """
    valid_modes = {"fast", "standard", "deep"}
    requested_mode = str(
        state.get("force_mode") or state.get("mode") or "standard"
    ).casefold()
    mode = requested_mode if requested_mode in valid_modes else "standard"
    question = str(state.get("question") or "").strip()
    primary_query = str(state.get("search_query") or question).strip()
    intent = "conversation" if state.get("intent") == "conversation" else "corpus"

    if (
        state.get("intent") == "external_search"
        or state.get("use_external_search") is True
        or _requests_external_information(question)
    ):
        search_query = primary_query or question
        return {
            "mode": mode,
            "intent": "external_search",
            "route": "external_search",
            "search_query": search_query,
            "queries": [],
            "retrieval_queries": [],
            "sub_questions": [],
            "research_plan": "Search online sources for this time-sensitive or explicitly external question.",
            "external_search_query": search_query,
            "external_search_status": "pending",
            "retry_count": 0,
        }

    if intent == "conversation":
        return {
            "mode": mode,
            "intent": intent,
            "route": "conversation",
            "queries": [],
            "retrieval_queries": [],
            "sub_questions": [],
            "research_plan": "Answer this conversation turn without transcript retrieval.",
            "retry_count": 0,
        }

    if not primary_query:
        primary_query = question

    max_sub_questions = domains.ycs.ask.rag.adaptive.params.MAX_SUB_QUESTIONS
    if mode == "fast":
        queries = _unique_queries([primary_query], limit=1)
        sub_questions: list[str] = []
        research_plan = "Search the transcript corpus once for the question."
    elif mode == "standard":
        supporting_query = (
            f"Examples, evidence, or cited observations supporting: {primary_query}"
        )
        candidates = state.get("sub_questions") or []
        secondary = [
            str(item)[:domains.ycs.ask.rag.adaptive.params.MAX_SUB_QUESTION_CHARS]
            for item in candidates
            if str(item).strip().casefold() != primary_query.casefold()
        ] or [supporting_query]
        queries = _unique_queries(
            [primary_query, *secondary],
            limit=2,
        )
        sub_questions = []
        research_plan = "Search the question and one supporting evidence facet."
    else:
        candidates = [
            str(item)[:domains.ycs.ask.rag.adaptive.params.MAX_SUB_QUESTION_CHARS]
            for item in (state.get("sub_questions") or [])
            if str(item).strip().casefold() != primary_query.casefold()
        ]
        candidates = _requested_scope_facets(candidates, question)
        if _unscoped_theme_request(question):
            candidates = list(params.CORPUS_THEME_FACETS)
        fallback_plan: dict = {}
        if not candidates:
            fallback_plan = (
                await domains.ycs.ask.rag.adaptive.nodes.plan.node.plan_research(
                    {**state, "question": question or primary_query},
                    llm,
                )
            )
            candidates = list(fallback_plan.get("sub_questions") or [])
        sub_questions = _unique_queries(candidates, limit=max_sub_questions)
        queries = _unique_queries(
            [primary_query, *sub_questions],
            limit=max_sub_questions + 1,
        )
        sub_questions = queries[1:]
        research_plan = str(
            (
                "Compare recurring themes using transcript evidence across the indexed videos."
                if _unscoped_theme_request(question)
                else fallback_plan.get("research_plan")
            )
            or f"Research {len(sub_questions)} transcript facets for the question."
        )

    return {
        "mode": mode,
        "intent": intent,
        "route": "search",
        "search_query": queries[0] if queries else primary_query,
        "queries": queries,
        "retrieval_queries": [],
        "sub_questions": sub_questions,
        "research_plan": research_plan,
        "retry_count": 0,
    }
