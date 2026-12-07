"""Classify YCS Ask intent and resolve any requested channel scope.

Entry-routing node. Honors `force_mode` when the caller already picked
a path (e.g. "force standard" for a debug query) — otherwise asks the
LLM. Also pulls channel/person names out of the question and resolves
them to `channel_id`s via a Neo4j Cypher call.

`_resolve_channel_ids` is the I/O helper for the auto-scope path —
deprecated `graphs/youtube/helpers.py:_resolve_channel_ids` (`L4-21`).
Kept inline here per CODE-CONVENTIONS pragmatism: it's used only by
this node and ~15 LOC of Cypher.
"""
from __future__ import annotations
from ai.ycs.agents.service import capture_llm_usage, record_llm_failure
from ai.ycs.prompts.service import resolve_prompt
import domains
from ai.ycs.agents.ask.telemetry import traced
from . import prompts, schemas
from .. import params
from ... import domain

import asyncio
import time


def _resolve_channel_ids(neo4j_graph, channel_names: list[str]) -> list[str]:
    """Resolve channel/person names → channel ids via Neo4j.
    Searches both `Channel.name` and `Channel.id` (case-insensitive).
    Returns [] on any Cypher error so the caller falls back to "all
    channels" rather than crashing the classification."""
    if not channel_names:
        return []
    patterns = [n.lower() for n in channel_names]
    try:
        source_label = domains.ycs.source.source.indexes.neo4j_index.params.SOURCE_LABEL
        results = neo4j_graph.query(
            f"MATCH (c:Channel:{source_label}) "
            "WHERE toLower(c.name) IN $names OR toLower(c.id) IN $names "
            "RETURN c.id AS channel_id",
            params = {"names": patterns},
        )
        ids = [r["channel_id"] for r in results if r.get("channel_id")]
        if ids:
            return ids
        # 2026-09-16 tier 2 (mirrors `retriever/neo4j.py`'s two-tier
        # lookup): the LLM often emits a shortened/approximate channel
        # name, so an exact miss retries as substring on the NAME only
        # (ids are opaque `UC…` strings — CONTAINS on them is noise).
        # Still empty → [] → caller falls back to "all channels".
        pats = [p for p in patterns if len(p) >= 3]
        if not pats:
            return []
        results = neo4j_graph.query(
            f"MATCH (c:Channel:{source_label}) "
            "WHERE any(_p IN $names "
            "WHERE toLower(c.name) CONTAINS _p) "
            "RETURN c.id AS channel_id",
            params = {"names": pats},
        )
        return [r["channel_id"] for r in results if r.get("channel_id")]
    except Exception:
        return []


@traced("rag.classify")
async def classify_query(
    state: dict, llm, neo4j_graph = None,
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
            "mode":          force,
            "intent":        "corpus",
            "sub_questions": [],
            "channel_ids":   channel_ids,
        }
    # provider-native structured output was hanging before
    # the first graph event on local dev runs. Use plain JSON + local
    # validation instead; same cross-provider pattern as graph-builder's
    # `ignore_tool_usage=True` fix.
    # 2026-09-15: history is formatted here (same truncation as
    # contextualize) so this node runs CONCURRENTLY with it (see
    # graph.py::_prepare) on identical information — follow-ups resolve
    # against history inside the classify call itself.
    history = state.get("conversation_history") or []
    parts: list[str] = []
    for turn in history[-params.MAX_HISTORY_TURNS:]:
        parts.append(
            f"Q: {turn['question']}\n"
            f"A: {turn['answer'][:params.MAX_HISTORY_ANSWER_CHARS]}"
        )
    formatted_history = "\n---\n".join(parts)
    chain = resolve_prompt(
        prompts.CLASSIFY_PROMPT,
        "ycs.ask.rag.classify",
    ) | llm
    try:
        domains.settings.llm_counter.service.set_node(node = "classify")
        payload = {"history": formatted_history, "question": state["question"]}

        async def invoke() -> object:
            started_at = time.monotonic()
            try:
                response = await asyncio.wait_for(
                    chain.ainvoke(payload),
                    timeout=params.CLASSIFY_TIMEOUT_S,
                )
            except Exception as error:
                record_llm_failure(
                    error,
                    duration_s=time.monotonic() - started_at,
                )
                raise
            await capture_llm_usage(
                response,
                duration_s=time.monotonic() - started_at,
            )
            return response

        response = await domains.settings.chat.service.resilient_ainvoke(
            invoke,
            attempts=2,
            wait_base_s=domains.ycs.ask.ai.params.RETRY.wait_base_s,
            max_wait_s=domains.ycs.ask.ai.params.RETRY.max_wait_s,
            retry_if=domains.ycs.ask.ai.domain.is_transient_model_error,
        )
        result = domain.parse_json_model_output(
            response.content, schemas.QueryClassification,
        )
        # 2026-09-24: `result.mode` is free-text LLM output — the prompt
        # states lowercase ('fast'/'standard'/'deep') but the model
        # doesn't always follow it (observed: "DEEP"). Routing already
        # tolerated this (`_route_by_mode` lowercases before comparing),
        # but the un-normalized value flowed straight into
        # `record_ask_run`'s `mode` metric label, splitting one mode's
        # data across two label values (`ycs_ask_run_total{mode="DEEP"}`
        # vs `mode="deep"`). Normalize once here so every consumer of
        # `state["mode"]` gets a consistent value.
        mode = (force or result.mode).lower()
        sub_questions = result.sub_questions if mode == "deep" else []
        if not channel_ids and result.channel_names and neo4j_graph:
            channel_ids = _resolve_channel_ids(
                neo4j_graph, result.channel_names,
            )
        return {
            "mode":          mode,
            "intent":        "corpus" if force else result.intent,
            "sub_questions": sub_questions,
            "channel_ids":   channel_ids,
        }
    except (asyncio.TimeoutError, Exception):
        # Both timeouts and rotator-exhaustion errors collapse to a safe
        return {
            "mode":          force or "standard",
            "intent":        "corpus",
            "sub_questions": [],
            "channel_ids":   channel_ids,
        }
