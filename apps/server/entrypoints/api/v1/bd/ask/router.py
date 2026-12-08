"""Book-scoped Ask API routes."""

from __future__ import annotations
import domains
from . import schemas, service

from typing import Annotated

from fastapi import APIRouter, Path, Query
from fastapi.responses import StreamingResponse


router = APIRouter()
SafeThreadId = Annotated[
    str,
    Path(
        min_length=1,
        max_length=128,
        pattern=domains.bd.ask.patterns.SAFE_SEGMENT_PATTERN,
    ),
]


@router.get("/threads")
async def get_threads(
    book_id: str = Query(
        min_length=1,
        max_length=128,
        pattern=domains.bd.ask.patterns.SAFE_SEGMENT_PATTERN,
    ),
) -> dict:
    return await service.get_threads(book_id)


@router.get("/history/{thread_id}")
async def get_history(thread_id: SafeThreadId) -> dict:
    return await service.get_history(thread_id)


@router.get("/usage/{thread_id}")
async def get_usage(thread_id: SafeThreadId) -> dict:
    return await service.get_usage(thread_id)


@router.post("/threads/{thread_id}/branch")
async def branch_thread(
    thread_id: SafeThreadId, payload: schemas.BranchRequest
) -> dict:
    return await service.branch_thread(thread_id, payload)


@router.delete("/threads/{thread_id}")
async def delete_thread(thread_id: SafeThreadId) -> dict:
    return await service.delete_thread(thread_id)


@router.post("/turns/{turn_id}/cancel")
async def cancel_turn(turn_id: int) -> dict:
    return await service.cancel_turn(turn_id)


@router.post("/turns/{turn_id}/resume")
async def resume_turn(turn_id: int) -> StreamingResponse:
    return await service.resume_turn(turn_id)


@router.post("/search/stream")
async def ask_stream(payload: schemas.AskRequest) -> StreamingResponse:
    return await service.ask_stream(payload)
