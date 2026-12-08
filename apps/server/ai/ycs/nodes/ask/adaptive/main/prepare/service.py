"""Resolve conversation context and classify YCS retrieval intent.

Question contextualization and intent classification run concurrently as
part of the prepare step. Contextualization skips the LLM when there is no
conversation history.
"""
from __future__ import annotations
import domains, infra
from . import params
from .. import domain
from ...... import agents, prompts

import asyncio
import time

from langchain_core.messages import HumanMessage


@infra.opentelemetry.service.node_tracer(
    prefix="coelhonexus.ycs.ask",
    workflow="coelhonexus.ycs.ask",
    stage="ask",
    span_prefix="coelhonexus.ycs.ask.node",
    state_attrs=lambda state: {
        "thread_id": state.get("thread_id") or "",
        "question.chars": len(state.get("question") or ""),
    },
)("contextualize")
async def contextualize_question(state: dict, llm) -> dict:
    """Rewrite the question when prior history exists."""
    history = state.get("conversation_history") or []
    if not history:
        return {"contextualized": True}

    parts: list[str] = []
    for turn in history[-params.MAX_HISTORY_TURNS :]:
        parts.append(
            f"Q: {turn['question']}\n"
            f"A: {turn['answer'][: params.MAX_HISTORY_ANSWER_CHARS]}"
        )
    formatted = "\n---\n".join(parts)

    system_prompt = prompts.ask.contextualizer.prompts.get_system_prompt()
    user_messages = [
        HumanMessage(
            content=(
                f"Conversation history:\n{formatted}\n\n"
                f"New question: {state['question']}"
            )
        )
    ]
    try:
        domains.settings.llm_counter.service.set_node(node="contextualize")
        contextualizer_agent = agents.ask.contextualizer.agent.contextualizer(
            llm,
            system_prompt=system_prompt,
        )
        generation_attributes = (
            domains.settings.observability.service.langfuse_generation_attributes()
        )
        invoke_config = (
            {"metadata": generation_attributes} if generation_attributes else None
        )

        async def invoke() -> object:
            started_at = time.monotonic()
            try:
                agent_result = await asyncio.wait_for(
                    contextualizer_agent.ainvoke(
                        {"messages": user_messages, "files": {}},
                        config=invoke_config,
                    ),
                    timeout=params.CONTEXTUALIZE_TIMEOUT_S,
                )
            except Exception as error:
                agents.service.record_llm_failure(
                    error,
                    duration_s=time.monotonic() - started_at,
                )
                raise
            await agents.service.capture_agent_usage(
                agent_result,
                duration_s=time.monotonic() - started_at,
            )
            return agent_result

        response = await domains.settings.chat.service.resilient_ainvoke(
            invoke,
            attempts=2,
            wait_base_s=domains.ycs.ask.ai.params.RETRY.wait_base_s,
            max_wait_s=domains.ycs.ask.ai.params.RETRY.max_wait_s,
            retry_if=domains.ycs.ask.ai.domain.is_transient_model_error,
        )
        result = agents.service.structured_or_recovered(
            response,
            agents.ask.schemas.ContextualizedQuestion,
        )
        if result is None:
            raise ValueError("the YCS Ask contextualizer returned no valid result")
        rewritten = domain.strip_think_tags(result.rewritten_question)
        if rewritten and rewritten != state["question"]:
            return {
                "question": rewritten,
                "search_query": rewritten,
                "contextualized": True,
            }
    except Exception:  # noqa: BLE001, S110 - contextualization is optional.
        pass
    return {"contextualized": True}


def _resolve_channel_ids(neo4j_graph, channel_names: list[str]) -> list[str]:
    """Resolve channel/person names → channel ids via Neo4j.
    Searches both `Channel.name` and `Channel.id` (case-insensitive).
    Returns [] on any Cypher error so the caller falls back to "all
    channels" rather than crashing the classification."""
    if not channel_names:
        return []
    patterns = [name.lower() for name in channel_names]
    try:
        source_label = domains.ycs.source.source.indexes.neo4j_index.params.SOURCE_LABEL
        results = neo4j_graph.query(
            f"MATCH (c:Channel:{source_label}) "
            "WHERE toLower(c.name) IN $names OR toLower(c.id) IN $names "
            "RETURN c.id AS channel_id",
            params={"names": patterns},
        )
        ids = [result["channel_id"] for result in results if result.get("channel_id")]
        if ids:
            return ids

        # 2026-09-16 tier 2 (mirrors `retriever/neo4j.py`'s two-tier
        # lookup): the LLM often emits a shortened/approximate channel
        # name, so an exact miss retries as substring on the NAME only
        # (ids are opaque `UC…` strings — CONTAINS on them is noise).
        # Still empty → [] → caller falls back to "all channels".
        pats = [pattern for pattern in patterns if len(pattern) >= 3]
        if not pats:
            return []
        results = neo4j_graph.query(
            f"MATCH (c:Channel:{source_label}) "
            "WHERE any(_p IN $names "
            "WHERE toLower(c.name) CONTAINS _p) "
            "RETURN c.id AS channel_id",
            params={"names": pats},
        )
        return [result["channel_id"] for result in results if result.get("channel_id")]
    except Exception:  # noqa: BLE001 - channel resolution must fail open.
        return []


@infra.opentelemetry.service.node_tracer(
    prefix="coelhonexus.ycs.ask",
    workflow="coelhonexus.ycs.ask",
    stage="ask",
    span_prefix="coelhonexus.ycs.ask.node",
    state_attrs=lambda state: {
        "thread_id": state.get("thread_id") or "",
        "question.chars": len(state.get("question") or ""),
    },
)("classify")
async def classify_query(
    state: dict,
    llm,
    neo4j_graph=None,
) -> dict:
    """Classify complexity + auto-detect channel scope.

    Routing precedence:
      1. `force_mode + channel_ids` already on state → skip LLM entirely
      2. LLM classifies; `force_mode` (if set) overrides the predicted
         `mode` but the LLM's `sub_questions` + `channel_names` are
         still used.
      3. Auto-resolve `channel_names` → `channel_ids` via Neo4j only
         when the caller didn't supply IDs."""
    channel_ids = state.get("channel_ids") or []
    force = state.get("force_mode")
    if force and channel_ids:
        return {
            "mode": force,
            "intent": "corpus",
            "sub_questions": [],
            "channel_ids": channel_ids,
        }

    # Keep the schema behind DeepAgents' structured-output tool rather than
    # the provider-native response-format path, which previously hung before
    # the first graph event on local development runs.
    # Format the same truncated history as contextualization so both
    # operations can run concurrently against identical information.
    history = state.get("conversation_history") or []
    parts: list[str] = []
    for turn in history[-params.MAX_HISTORY_TURNS :]:
        parts.append(
            f"Q: {turn['question']}\n"
            f"A: {turn['answer'][: params.MAX_HISTORY_ANSWER_CHARS]}"
        )
    formatted_history = "\n---\n".join(parts)
    system_prompt = prompts.ask.query_classifier.prompts.get_system_prompt()
    user_messages = [
        HumanMessage(
            content=(
                f"History:\n{formatted_history}\n\n"
                f"Question:\n{state['question']}"
            )
        )
    ]
    try:
        domains.settings.llm_counter.service.set_node(node="classify")
        classifier_agent = agents.ask.query_classifier.agent.query_classifier(
            llm,
            system_prompt=system_prompt,
        )
        generation_attributes = (
            domains.settings.observability.service.langfuse_generation_attributes()
        )
        invoke_config = (
            {"metadata": generation_attributes} if generation_attributes else None
        )

        async def invoke() -> object:
            started_at = time.monotonic()
            try:
                agent_result = await asyncio.wait_for(
                    classifier_agent.ainvoke(
                        {"messages": user_messages, "files": {}},
                        config=invoke_config,
                    ),
                    timeout=params.CLASSIFY_TIMEOUT_S,
                )
            except Exception as error:
                agents.service.record_llm_failure(
                    error,
                    duration_s=time.monotonic() - started_at,
                )
                raise
            await agents.service.capture_agent_usage(
                agent_result,
                duration_s=time.monotonic() - started_at,
            )
            return agent_result

        response = await domains.settings.chat.service.resilient_ainvoke(
            invoke,
            attempts=2,
            wait_base_s=domains.ycs.ask.ai.params.RETRY.wait_base_s,
            max_wait_s=domains.ycs.ask.ai.params.RETRY.max_wait_s,
            retry_if=domains.ycs.ask.ai.domain.is_transient_model_error,
        )
        result = agents.service.structured_or_recovered(
            response,
            agents.ask.schemas.QueryClassification,
        )
        if result is None:
            raise ValueError("the YCS Ask query classifier returned no valid result")

        # Normalize free-text LLM output once so all consumers of mode use
        # consistent values (the model sometimes returns values like "DEEP").
        mode = (force or result.mode).lower()
        sub_questions = result.sub_questions if mode == "deep" else []
        if not channel_ids and result.channel_names and neo4j_graph:
            channel_ids = _resolve_channel_ids(neo4j_graph, result.channel_names)
        return {
            "mode": mode,
            "intent": "corpus" if force else result.intent,
            "sub_questions": sub_questions,
            "channel_ids": channel_ids,
        }
    except Exception:  # noqa: BLE001 - classification must retain its safe route.
        return {
            "mode": force or "standard",
            "intent": "corpus",
            "sub_questions": [],
            "channel_ids": channel_ids,
        }


async def prepare(state: dict, llm, neo4j_graph=None) -> dict:
    """Resolve follow-up context and channel scope concurrently."""
    contextualized, classified = await asyncio.gather(
        contextualize_question(state, llm),
        classify_query(state, llm, neo4j_graph),
    )
    return {**contextualized, **classified}
