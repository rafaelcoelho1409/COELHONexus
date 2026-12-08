"""Adaptive effort classification and bounded research planning."""

from __future__ import annotations
import logging
import re
import domains
from ...... import agents, graphs, skills

from langgraph.runtime import Runtime


logger = logging.getLogger(__name__)


def _requests_external_information(question: str) -> bool:
    """Recognize explicit freshness, outside-comparison, or web-search requests."""
    normalized = re.sub(r"[^a-z0-9]+", " ", question.casefold()).strip()
    words = set(normalized.split())
    freshness = {
        "latest",
        "current",
        "currently",
        "recent",
        "recently",
        "today",
        "now",
        "newest",
        "breaking",
        "news",
    }
    phrases = (
        "up to date",
        "as of",
        "this year",
        "this month",
        "what s new",
        "search the web",
        "search web",
        "search online",
        "search the internet",
        "search internet",
        "look online",
        "look it up online",
        "find online",
        "check online",
        "browse online",
        "research online",
        "web search",
        "internet search",
        "online search",
        "web sources",
        "internet sources",
        "on the web",
        "on the internet",
        "use web search",
        "use the web",
        "use the internet",
        "outside the book",
        "beyond the book",
        "outside sources",
        "other sources",
        "compare with",
        "compare against",
    )
    explicit_search = re.search(
        r"\b(?:search(?:ing)?|look(?:ing)?|find|check|browse|research)\b.{0,48}\b(?:web|internet|online)\b",
        normalized,
    )
    return (
        bool(words & freshness)
        or explicit_search is not None
        or any(phrase in normalized for phrase in phrases)
    )


def _fallback_plan(state: dict, error: Exception) -> dict:
    """Keep book retrieval available when the planner's model output fails."""
    question = str(state.get("question", "")).strip()
    use_external_search = _requests_external_information(question)
    forced = str(state.get("force_mode", "standard")).casefold()
    mode = forced if forced in {"fast", "standard", "deep"} else "standard"
    max_questions = graphs.ask.adaptive.params.MAX_RESEARCH_QUESTIONS
    max_sub_questions = graphs.ask.adaptive.params.MAX_RESEARCH_SUB_QUESTIONS
    supplied = state.get("supplied_sub_questions") or []
    candidates = list(
        dict.fromkeys(str(item).strip() for item in supplied if str(item).strip())
    )
    if mode == "fast":
        queries = [question] if question else []
    elif candidates:
        query_limit = 2 if mode == "standard" else max_questions
        secondary = [
            item for item in candidates if item.casefold() != question.casefold()
        ]
        queries = list(
            dict.fromkeys(
                ([question] if question else []) + secondary[:max_sub_questions]
            )
        )[:query_limit]
    elif question:
        if mode == "deep":
            queries = [
                question,
                (f"Examples or cases the author uses to support: {question}"),
                (
                    "Cited authorities or observations the author uses to support: "
                    f"{question}"
                ),
                (
                    "The author's explicit reasoning, qualifications, or limits related to: "
                    f"{question}"
                ),
            ][:max_questions]
        else:
            queries = [
                question,
                (
                    "Examples, cases, or cited authorities the author uses to support: "
                    f"{question}"
                ),
            ]
    else:
        queries = []

    if isinstance(error, TimeoutError):
        logger.warning(
            "BD Ask planner exceeded its %.0fs deadline; using bounded deterministic search queries",
            agents.ask.params.PLANNER_TIMEOUT_S,
        )
    else:
        logger.exception(
            "BD Ask planner failed; using bounded deterministic search queries"
        )
    return {
        "mode": mode,
        "intent": "book",
        "use_external_search": use_external_search,
        "external_search_query": question if use_external_search else "",
        "sub_questions": [
            query for query in queries if query.casefold() != question.casefold()
        ]
        if mode == "deep"
        else [],
        "queries": queries,
        "research_plan": "Planner unavailable; search the original question and scoped evidence queries.",
        "neo4j_intent": domains.bd.ingestion.source.retrieval.schemas.Neo4jQueryIntent().model_dump(
            mode="json"
        ),
        "planning_error_type": agents.ask.service.failure_type(error),
        "retry_count": 0,
    }


async def plan_research(
    state: dict,
    runtime: Runtime[graphs.ask.adaptive.entities.AskContext],
) -> dict:
    max_questions = graphs.ask.adaptive.params.MAX_RESEARCH_QUESTIONS
    max_sub_questions = graphs.ask.adaptive.params.MAX_RESEARCH_SUB_QUESTIONS
    domains.settings.llm_counter.service.set_node(node="plan_research")
    try:
        plan = await agents.ask.service.invoke(
            runtime.context.planner,
            agents.ask.schemas.AskPlan,
            {
                "book_id": runtime.context.book_id,
                "question": state.get("question", ""),
                "requested_mode": state.get("force_mode", ""),
                "conversation_history": state.get("conversation_history", [])[-6:],
                "candidate_sub_questions": state.get("supplied_sub_questions", [])[
                    :max_sub_questions
                ],
            },
            timeout_s=agents.ask.params.PLANNER_TIMEOUT_S,
            skill_files=skills.service.files_for("ask_planner"),
        )
    except Exception as error:  # noqa: BLE001 — retain a usable retrieval route when planning fails.
        return _fallback_plan(state, error)
    forced = str(state.get("force_mode", "")).casefold()
    mode = forced if forced in {"fast", "standard", "deep"} else plan.mode
    question = str(state.get("question", "")).strip()
    candidates = (
        plan.sub_questions or state.get("supplied_sub_questions") or [question]
    )[:max_sub_questions]
    candidates = list(
        dict.fromkeys(str(item).strip() for item in candidates if str(item).strip())
    )
    if mode == "fast":
        queries = [question] if question else []
    else:
        query_limit = 2 if mode == "standard" else max_questions
        evidence_query = (
            "Specific examples, observations, data, or cited sources supporting: "
            f"{question}"
        )
        secondary = [
            item for item in candidates if item.casefold() != question.casefold()
        ]
        if not secondary and question:
            secondary = [evidence_query]
        queries = list(
            dict.fromkeys(
                ([question] if question else []) + secondary[:max_sub_questions]
            )
        )[:query_limit]
    # The model's intent and boolean are advisory. An explicit request for
    # current information or an online search must reach the retrieval graph,
    # even if the planner accidentally labels it as conversation or omits the
    # external-search flag.
    external_search_requested = (
        _requests_external_information(question) or plan.use_external_search
    )
    intent = "book" if external_search_requested else plan.intent
    use_external_search = external_search_requested
    external_search_query = (
        plan.external_search_query.strip() if use_external_search else ""
    ) or (question if use_external_search else "")
    deep_sub_questions = [
        query for query in queries if query.casefold() != question.casefold()
    ]
    return {
        "mode": mode,
        "intent": intent,
        "use_external_search": use_external_search,
        "external_search_query": external_search_query,
        "sub_questions": deep_sub_questions if mode == "deep" else [],
        "queries": queries,
        "research_plan": plan.strategy,
        "neo4j_intent": plan.neo4j_intent.model_dump(mode="json"),
        "retry_count": 0,
    }
