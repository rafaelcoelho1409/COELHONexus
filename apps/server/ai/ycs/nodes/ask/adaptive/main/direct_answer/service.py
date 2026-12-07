"""Generate a corpus-free answer for conversational YCS Ask turns.

Single LLM call, no retrieval. The classifier may route greetings and
app-meta questions here; factual video questions always go through a
retrieval path, even when their effort mode is FAST.
"""
from __future__ import annotations
from ai.ycs.agents.service import capture_llm_usage, record_llm_failure
from ai.ycs.prompts.service import resolve_prompt
from ai.ycs.agents.ask import messages
import domains
from ai.ycs.agents.ask.telemetry import traced
from . import params, prompts
from .. import domain

import asyncio
import logging
import random
import time


logger = logging.getLogger(__name__)


async def _hedged_ainvoke(chain, payload: dict, *, timeout_s: float):
    """Race a delayed duplicate for this short, latency-sensitive reply."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout_s
    started_at = time.monotonic()
    fire_now = asyncio.Event()
    invokes = 0
    last_error: Exception | None = None

    async def invoke_once() -> object:
        nonlocal invokes
        invokes += 1
        invoke_started_at = time.monotonic()
        try:
            response = await chain.ainvoke(payload)
        except Exception as error:
            record_llm_failure(
                error,
                duration_s=time.monotonic() - invoke_started_at,
            )
            raise
        await capture_llm_usage(
            response,
            duration_s=time.monotonic() - invoke_started_at,
        )
        return response

    async def invoke_after_delay() -> object:
        try:
            await asyncio.wait_for(
                fire_now.wait(),
                timeout=params.DIRECT_ANSWER.hedge_after_s,
            )
        except asyncio.TimeoutError:
            pass
        return await invoke_once()

    async def backoff(attempt: int) -> None:
        delay = params.DIRECT_ANSWER.backoff_s[
            min(attempt, len(params.DIRECT_ANSWER.backoff_s) - 1)
        ]
        delay *= 1.0 + random.random() * 0.2
        logger.warning(
            "YCS direct answer hedge armed after a transient failure; invoke %d/%d",
            invokes,
            params.DIRECT_ANSWER.max_invokes,
        )
        await asyncio.sleep(delay)

    pending: set[asyncio.Task] = set()
    try:
        pending.add(asyncio.ensure_future(invoke_once()))
        pending.add(asyncio.ensure_future(invoke_after_delay()))
        attempt = 0
        while pending:
            remaining = deadline - loop.time()
            if remaining <= 0:
                error = asyncio.TimeoutError(
                    f"direct answer exceeded its {timeout_s}s time limit"
                )
                record_llm_failure(
                    error,
                    duration_s=time.monotonic() - started_at,
                )
                raise error
            done, pending = await asyncio.wait(
                pending,
                timeout=remaining,
                return_when=asyncio.FIRST_COMPLETED,
            )
            if not done:
                error = asyncio.TimeoutError(
                    f"direct answer exceeded its {timeout_s}s time limit"
                )
                record_llm_failure(
                    error,
                    duration_s=time.monotonic() - started_at,
                )
                raise error
            for task in done:
                try:
                    response = task.result()
                except Exception as error:  # noqa: BLE001 — classify before retrying.
                    last_error = error
                    if not domains.ycs.ask.ai.domain.is_transient_model_error(error):
                        for pending_task in pending:
                            pending_task.cancel()
                        raise
                    fire_now.set()
                    if invokes < params.DIRECT_ANSWER.max_invokes and not pending:
                        await backoff(attempt)
                        attempt += 1
                        pending.add(asyncio.ensure_future(invoke_once()))
                    continue
                for pending_task in pending:
                    pending_task.cancel()
                return response
        if last_error is not None:
            raise last_error
        raise RuntimeError("direct answer completed without a response")
    finally:
        fire_now.set()
        for pending_task in pending:
            pending_task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)


@traced("rag.direct_answer")
async def direct_answer(state: dict, llm) -> dict:
    """Answer a conversational turn without making corpus claims."""
    chain = resolve_prompt(
        prompts.DIRECT_ANSWER_PROMPT,
        "ycs.ask.rag.direct_answer",
    ) | llm
    try:
        domains.settings.llm_counter.service.set_node(node = "direct_answer")
        # 2026-09-15: hedged racer (Tail-at-Scale) instead of plain
        # retry — primary + one duplicate fired at +20s, first wins.
        # Healthy path pays zero extra; slow tail gets raced, not
        # waited out twice. Raises last error unchanged, so the
        # handlers below behave exactly as before.
        response = await _hedged_ainvoke(
            chain,
            {
                "question": state["question"],
                "history":  messages.history_to_messages(state.get("conversation_history")),
            },
            timeout_s=params.DIRECT_ANSWER.timeout_s,
        )
        return {
            "generation":        messages.strip_think_tags(response.content),
            "grounded":          False,
            "citations":         [],
            "retrieval_sources": [],
        }
    except asyncio.TimeoutError:
        return {
            "generation": (
                "Error generating answer: the model did not respond within "
                f"{int(params.DIRECT_ANSWER.timeout_s)}s. Please retry."
            ),
            "grounded": False,
        }
    except Exception as e:
        # The "Error generating answer:" prefix is what the web client reads as a failed turn (see the generate node).
        return {"generation": f"Error generating answer: {e}", "grounded": False}
