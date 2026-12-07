"""Resolve follow-up questions against recent conversation history.

If conversation history exists, rewrite the question to be standalone
("tell me more about that" → "tell me more about Elon Musk's views on
AGI"). Short-circuits with zero LLM cost when history is empty.
"""
from __future__ import annotations
from ai.ycs.agents.service import capture_llm_usage, record_llm_failure
from ai.ycs.prompts.service import resolve_prompt
from ai.ycs.agents.ask import messages
import domains
from ai.ycs.agents.ask.telemetry import traced
from . import prompts
from .. import params
from ... import domain

import asyncio
import time


@traced("rag.contextualize")
async def contextualize_question(state: dict, llm) -> dict:
    """Rewrite the question when prior history exists."""
    history = state.get("conversation_history") or []
    if not history:
        return {"contextualized": True}

    parts: list[str] = []
    for turn in history[-params.MAX_HISTORY_TURNS:]:
        parts.append(
            f"Q: {turn['question']}\n"
            f"A: {turn['answer'][:params.MAX_HISTORY_ANSWER_CHARS]}"
        )
    formatted = "\n---\n".join(parts)

    chain = resolve_prompt(
        prompts.CONTEXTUALIZE_PROMPT,
        "ycs.ask.rag.contextualize",
    ) | llm
    try:
        domains.settings.llm_counter.service.set_node(node = "contextualize")
        payload = {"history": formatted, "question": state["question"]}

        async def invoke() -> object:
            started_at = time.monotonic()
            try:
                response = await asyncio.wait_for(
                    chain.ainvoke(payload),
                    timeout=params.CONTEXTUALIZE_TIMEOUT_S,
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
        rewritten = messages.strip_think_tags(response.content)
        if rewritten and rewritten != state["question"]:
            return {
                "question":       rewritten,
                "search_query":   rewritten,
                "contextualized": True,
            }
    except (asyncio.TimeoutError, Exception):
        pass
    return {"contextualized": True}
