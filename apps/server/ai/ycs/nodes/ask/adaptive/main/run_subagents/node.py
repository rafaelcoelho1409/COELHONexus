"""Bounded YCS sub-question fan-out adapter."""
from __future__ import annotations

import asyncio
import logging
import os

import domains


logger = logging.getLogger(__name__)
_subagent_semaphore: asyncio.Semaphore | None = None


def _get_subagent_semaphore() -> asyncio.Semaphore:
    global _subagent_semaphore
    if _subagent_semaphore is None:
        try:
            default_limit = domains.ycs.ask.rag.adaptive.params.SUBAGENT_CONCURRENCY
            limit = max(1, int(os.getenv("KD_SUBAGENT_CONCURRENCY", str(default_limit))))
        except ValueError:
            limit = max(1, domains.ycs.ask.rag.adaptive.params.SUBAGENT_CONCURRENCY)
        _subagent_semaphore = asyncio.Semaphore(limit)
    return _subagent_semaphore


async def run_subagents(state: dict, retriever) -> dict:
    channel_ids = state.get("channel_ids") or []
    parent_question = state.get("question", "") or ""
    route = state.get("route") or "search"
    thread_id = state.get("thread_id") or ""

    async def run_one(sub_question: str) -> dict:
        async with _get_subagent_semaphore():
            return await domains.ycs.ask.rag.adaptive.nodes.subagent.node.retrieve_subquestion_evidence(
                {
                    "sub_question": sub_question,
                    "parent_question": parent_question,
                    "channel_ids": channel_ids,
                    "route": route,
                    "thread_id": thread_id,
                },
                retriever,
            )

    return await domains.ycs.ask.rag.adaptive.nodes.subagent.node.run_subagents_bounded(
        state.get("sub_questions") or [],
        run_one=run_one,
        deadline_s=domains.ycs.ask.rag.adaptive.nodes.subagent.params.DEEP_EVIDENCE_FANOUT_DEADLINE_S,
        route=route,
    )
