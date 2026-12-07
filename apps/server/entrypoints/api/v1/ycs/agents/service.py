"""ycs/agents service — builders for the Ask runtime (graph + LLM clients)."""
from __future__ import annotations
import ai, domains, infra

import logging

from fastapi import HTTPException, Request


# The local set makes same-pod cancellation immediate; the Valkey flag lets
# the stream observe cancellation when the API request lands on another pod.
_CANCELLED_TURN_IDS: set[int] = set()
CANCEL_FLAG_TTL_S = 1_800
CANCEL_VALKEY_TIMEOUT_S = 1.0
logger = logging.getLogger(__name__)


def _cancel_flag_key(turn_id: int) -> str:
    return f"coelhonexus:ycs:ask:cancel:{turn_id}"


async def mark_turn_cancelled(turn_id: int) -> None:
    _CANCELLED_TURN_IDS.add(turn_id)
    try:
        async with infra.valkey.service.client(
            connect_timeout_s = CANCEL_VALKEY_TIMEOUT_S,
            op_timeout_s = CANCEL_VALKEY_TIMEOUT_S,
        ) as redis:
            await infra.valkey.service.set_flag(
                redis,
                _cancel_flag_key(turn_id),
                CANCEL_FLAG_TTL_S,
                error_label = f"[ycs:cancel] Valkey flag failed for turn_id={turn_id}",
            )
    except Exception as error:
        logger.warning(
            f"[ycs:cancel] Valkey unavailable for turn_id={turn_id}: "
            f"{type(error).__name__}: {error}"
        )


async def is_turn_cancelled(
    turn_id: int | None,
    redis: infra.valkey.service.ValkeyClient | None = None,
) -> bool:
    if turn_id is None:
        return False
    if turn_id in _CANCELLED_TURN_IDS:
        return True
    if redis is None:
        return False
    return await infra.valkey.service.flag_is_set(redis, _cancel_flag_key(turn_id))


async def clear_turn_cancelled(
    turn_id: int | None,
    redis: infra.valkey.service.ValkeyClient | None = None,
) -> None:
    if turn_id is None:
        return
    _CANCELLED_TURN_IDS.discard(turn_id)
    if redis is not None:
        await infra.valkey.service.clear_flag(redis, _cancel_flag_key(turn_id))
        return
    try:
        async with infra.valkey.service.client(
            connect_timeout_s = CANCEL_VALKEY_TIMEOUT_S,
            op_timeout_s = CANCEL_VALKEY_TIMEOUT_S,
        ) as client:
            await infra.valkey.service.clear_flag(client, _cancel_flag_key(turn_id))
    except Exception as error:
        logger.warning(
            f"[ycs:cancel] Valkey flag cleanup failed for turn_id={turn_id}: "
            f"{type(error).__name__}: {error}"
        )


async def build_graph_from_request(request: Request):
    """Build the adaptive RAG graph and its request-scoped dependencies.

    The graph topology is reusable; models and retrieval services are passed
    through LangGraph's runtime context for each invocation. The chat model
    comes from `app.state.llm` (not a BYOK override).

    BYOK exclusive-override was dropped — routing one user key through a shared
    fallback defeats explicit provider choice; graph calls use the configured endpoint path."""
    app = request.app
    context = ai.ycs.graphs.ask.adaptive.entities.AskContext(
        retriever=app.state.smart_retriever,
        grader=app.state.grader,
        model=app.state.llm,
        neo4j_graph=app.state.neo4j_graph,
        fast_model=getattr(app.state, "llm_fast", None),
    )
    graph = ai.ycs.graphs.ask.adaptive.graphs.adaptive_rag_graph(
        checkpointer=None,
    )
    return graph, context


def build_deprecated_llm_chain():
    """Backward-compat name kept for `main.py` lifespan importers."""
    return domains.settings.chat.service.build_chat_model(
        timeout_s    = 600.0,
    )


def build_fast_llm_chain():
    """Dedicated FAST-mode client (2026-09-15): short outputs only
    (2–5 sentences by prompt contract), so `max_tokens=350` bounds
    cost/latency tails. Timeout comfortably above direct_answer's
    90s node bound (the node governs, this is backstop)."""
    return domains.settings.chat.service.build_chat_model(
        timeout_s    = 120.0,
        max_tokens   = 350,
    )


async def _raise_if_embedding_migration_needed() -> None:
    """2026-09-15: shares the SAME check `api/v1/ycs/content/router.py`
    uses before every Videos-tab dispatch. This endpoint (the Source
    tab's "Continue to Qdrant" follow-up, `static/js/ycs/ingest.js`) and
    `/pipeline` below (when `include_qdrant`) had NO gate at all before
    this — either can write a video's vectors under a DIFFERENT model
    than everything already in the active collection, exactly the
    silent-corpus-fragmentation failure mode the gate exists to
    prevent. See `domains.ycs.ingestion.embedding_migration.check_migration_needed_now`
    for the actual check."""
    mismatch = await domains.ycs.ingestion.embedding_migration.service.check_migration_needed_now()
    if mismatch is not None:
        raise HTTPException(
            status_code = 423,
            detail = {
                "error": "embedding_migration_required",
                "message": (
                    f"The configured embedding model changed from "
                    f"{mismatch['from_model']!r} to {mismatch['to_model']!r} "
                    f"since the last ingestion. Start a migration "
                    f"(POST /api/v1/ycs/content/embedding-migration/start) "
                    f"before ingesting more videos."
                ),
                **mismatch,
            },
        )
