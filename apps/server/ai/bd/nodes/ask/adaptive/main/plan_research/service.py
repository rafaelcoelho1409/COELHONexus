"""Adaptive effort classification and bounded research planning."""
from __future__ import annotations
import logging
import domains
from ...... import agents, graphs

from langgraph.runtime import Runtime

logger = logging.getLogger(__name__)


def _fallback_plan(state: dict, error: Exception) -> dict:
    """Keep book retrieval available when the planner's model output fails."""
    question = str(state.get("question", "")).strip()
    forced = str(state.get("force_mode", "standard")).casefold()
    mode = forced if forced in {"fast", "standard", "deep"} else "standard"
    max_questions = graphs.ask.adaptive.params.MAX_RESEARCH_QUESTIONS
    supplied = state.get("supplied_sub_questions") or []
    candidates = list(dict.fromkeys(
        str(item).strip() for item in supplied if str(item).strip()
    ))
    if mode == "fast":
        queries = [question] if question else []
    elif candidates:
        query_limit = 2 if mode == "standard" else max_questions
        secondary = [item for item in candidates if item.casefold() != question.casefold()]
        queries = list(dict.fromkeys(([question] if question else []) + secondary))[:query_limit]
    elif question:
        queries = [
            question,
            f"Studies, data, and research sources the author cites to support: {question}",
        ]
        if mode == "deep":
            queries.extend([
                f"Clinical observations, examples, or case evidence the author uses to support: {question}",
                f"Reasoning or qualifications the author gives about evidence for: {question}",
            ])
        queries = queries[:max_questions if mode == "deep" else 2]
    else:
        queries = []

    logger.exception("BD Ask planner failed; using bounded deterministic search queries")
    return {
        "mode": mode,
        "intent": "book",
        "use_external_search": False,
        "external_search_query": question,
        "sub_questions": [query for query in queries if query.casefold() != question.casefold()]
        if mode == "deep" else [],
        "queries": queries,
        "research_plan": "Planner unavailable; search the original question and scoped evidence queries.",
        "neo4j_intent": domains.bd.rag.source.retrieval.schemas.Neo4jQueryIntent().model_dump(mode = "json"),
        "planning_error_type": agents.ask.service.failure_type(error),
        "retry_count": 0,
    }

async def plan_research(
    state: dict,
    runtime: Runtime[graphs.ask.adaptive.entities.AskContext],
) -> dict:
    max_questions = graphs.ask.adaptive.params.MAX_RESEARCH_QUESTIONS
    domains.settings.llm_counter.service.set_node(node = "plan_research")
    try:
        plan = await agents.ask.service.invoke(
            runtime.context.planner,
            agents.ask.schemas.AskPlan,
            {
                "book_id": runtime.context.book_id,
                "question": state.get("question", ""),
                "requested_mode": state.get("force_mode", ""),
                "conversation_history": state.get("conversation_history", [])[-6:],
                "candidate_sub_questions": state.get("supplied_sub_questions", [])[:max_questions],
            },
        )
    except Exception as error:  # noqa: BLE001 — retain a usable retrieval route when planning fails.
        return _fallback_plan(state, error)
    forced = str(state.get("force_mode", "")).casefold()
    mode = forced if forced in {"fast", "standard", "deep"} else plan.mode
    question = str(state.get("question", "")).strip()
    candidates = (
        plan.sub_questions or state.get("supplied_sub_questions") or [question]
    )[:max_questions]
    candidates = list(dict.fromkeys(str(item).strip() for item in candidates if str(item).strip()))
    if mode == "fast":
        queries = [question] if question else []
    else:
        query_limit = 2 if mode == "standard" else max_questions
        evidence_query = (
            "Specific examples, observations, data, or cited sources supporting: "
            f"{question}"
        )
        secondary = [item for item in candidates if item.casefold() != question.casefold()]
        if not secondary and question:
            secondary = [evidence_query]
        queries = list(dict.fromkeys(([question] if question else []) + secondary))[:query_limit]
    intent = plan.intent
    use_external_search = plan.use_external_search and intent == "book"
    deep_sub_questions = [
        query for query in queries
        if query.casefold() != question.casefold()
    ]
    return {
        "mode": mode,
        "intent": intent,
        "use_external_search": use_external_search,
        "external_search_query": plan.external_search_query.strip() or question,
        "sub_questions": deep_sub_questions if mode == "deep" else [],
        "queries": queries,
        "research_plan": plan.strategy,
        "neo4j_intent": plan.neo4j_intent.model_dump(mode = "json"),
        "retry_count": 0,
    }
