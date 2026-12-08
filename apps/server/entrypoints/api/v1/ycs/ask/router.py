"""YCS question answering, conversations, and feedback routes."""

from __future__ import annotations
import domains, infra
from . import schemas, service

import logging, time, uuid

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse


router = APIRouter()

logger = logging.getLogger(__name__)


@router.get("/usage/{thread_id}")
async def get_thread_usage(thread_id: str) -> dict:
    """Aggregate LLM usage for one Ask conversation (models + tokens per
    node, and totals) — mirrors Ingestion's per-video LLM drawer."""
    return await domains.settings.llm_counter.service.read_counters("ycs", thread_id)


@router.post("/endpoint/ping")
async def endpoint_ping(request: Request) -> dict:
    """Connectivity check against the live chat model."""
    llm = getattr(request.app.state, "llm", None)
    if llm is None:
        return {
            "status": "error",
            "error": "chat model not initialized",
        }
    start = time.monotonic()
    try:
        response = await llm.ainvoke("ping")
    except Exception as e:
        return {
            "status": "error",
            "error": f"{type(e).__name__}: {str(e)[:300]}",
        }
    elapsed_ms = int((time.monotonic() - start) * 1000)
    reply = getattr(response, "content", "") or ""
    if isinstance(reply, list):
        reply = " ".join(
            block.get("text", "") if isinstance(block, dict) else str(block)
            for block in reply
        )
    # 2026-09-18: was a hardcoded provider-guess
    # string — a stale, client-side guess at the external endpoint's own
    # deployment count, which lives entirely outside this repo now and can
    # change without this client knowing. Report the REAL resolved
    # deployment from response_metadata instead, same as every other
    # model-name read this session (capture_llm_usage, code_synth's
    # _resolve_model_id) — actually informative for a connectivity check.
    meta = getattr(response, "response_metadata", None) or {}
    model = meta.get("model_name") or meta.get("model") or "unknown"
    return {
        "status": "ok",
        "model": model,
        "ms": elapsed_ms,
        "reply": str(reply)[:200],
    }


@router.get("/history/{thread_id}")
async def get_thread_history(thread_id: str, request: Request) -> dict:
    """Return Q+A history for thread_id; empty list for default sentinel or unknown thread."""
    if (
        not thread_id
        or thread_id == domains.ycs.ask.source.conversation.params.DEFAULT_THREAD_ID
    ):
        return {"thread_id": thread_id, "items": [], "total": 0}
    items = await domains.ycs.ask.source.conversation.service.list_thread_messages(
        request.app.state.pg_url,
        thread_id,
    )
    return {"thread_id": thread_id, "items": items, "total": len(items)}


@router.get("/threads")
async def get_threads(request: Request) -> dict:
    """List existing threads most-recent first; each item has thread_id/turn_count/last_seen/first_question."""
    items = await domains.ycs.ask.source.conversation.service.list_threads(
        request.app.state.pg_url
    )
    return {"items": items, "total": len(items)}


@router.post("/threads/{thread_id}/branch")
async def branch_thread_endpoint(
    thread_id: str,
    request: Request,
) -> dict:
    """Branch a thread at up_to_created_at (copies whole source if absent); returns new_thread_id + copied count."""
    if (
        not thread_id
        or thread_id == domains.ycs.ask.source.conversation.params.DEFAULT_THREAD_ID
    ):
        raise HTTPException(
            status_code=400,
            detail="cannot branch the default sentinel",
        )
    try:
        body = await request.json()
    except Exception:
        body = {}
    up_to = (body.get("up_to_created_at") or "").strip() or None
    new_thread_id = (uuid.uuid4().hex)[:12]
    n = await domains.ycs.ask.source.conversation.service.branch_thread(
        request.app.state.pg_url,
        thread_id,
        up_to,
        new_thread_id,
    )
    return {"new_thread_id": new_thread_id, "copied": n}


@router.delete("/threads/{thread_id}")
async def delete_thread_endpoint(
    thread_id: str,
    request: Request,
) -> dict:
    """Delete thread + all its turns; returns deleted row count (0 if not found); default sentinel is a no-op."""
    if (
        not thread_id
        or thread_id == domains.ycs.ask.source.conversation.params.DEFAULT_THREAD_ID
    ):
        return {"deleted": 0}
    n = await domains.ycs.ask.source.conversation.service.delete_thread(
        request.app.state.pg_url, thread_id
    )
    return {"deleted": n}


@router.post("/turns/{turn_id}/cancel")
async def cancel_turn_endpoint(
    turn_id: int,
    request: Request,
) -> dict:
    """Mark turn for early SSE exit and delete its PG row; idempotent (second call returns deleted=0)."""
    await service.mark_turn_cancelled(turn_id)
    try:
        n = await domains.ycs.ask.source.conversation.service.delete_turn(
            request.app.state.pg_url, turn_id
        )
    except Exception as e:
        logger.warning(
            f"[ycs:cancel] delete_turn({turn_id}) failed: {type(e).__name__}: {e}"
        )
        n = 0
    return {"cancelled": True, "deleted": n}


@router.post("/turns/{turn_id}/resume")
async def resume_turn_endpoint(
    turn_id: int,
    request: Request,
) -> StreamingResponse:
    """Continue an interrupted Ask graph from its most recent checkpoint."""
    return await service.resume_turn(turn_id, request)


@router.post("/search")
async def rag_search(
    payload: schemas.RAGSearchRequest,
    request: Request,
) -> dict:
    """Agentic RAG: cache check → history load → graph.ainvoke() → save turn → cache response."""
    return await service.search(payload, request)


@router.post("/feedback")
async def ask_feedback(payload: schemas.AskFeedbackRequest) -> dict:
    """User rating for an ask turn. Fire-and-forget by design (score writes
    must never fail a request): returns `accepted` when the payload is
    valid; the `user.feedback` score lands on the turn's trace."""
    infra.langfuse.service.record_score(
        "coelhonexus.shared.user.score.feedback",
        payload.rating,
        trace_id=payload.trace_id,
        comment=payload.comment or None,
    )
    return {"accepted": True}


@router.post("/search/stream")
async def rag_search_stream(
    payload: schemas.RAGSearchRequest,
    request: Request,
) -> StreamingResponse:
    """Streaming agentic RAG via SSE; one event per node completion; saves final answer to Postgres."""
    return await service.search_stream(payload, request)
