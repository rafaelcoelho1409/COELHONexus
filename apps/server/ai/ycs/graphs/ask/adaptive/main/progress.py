"""Custom-stream progress helpers for the YCS adaptive Ask graph."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from inspect import isawaitable

from langgraph.config import get_stream_writer


async def run_node(node: str, operation: Callable[[], dict | Awaitable[dict]]) -> dict:
    """Emit node lifecycle events so the YCS graph can show active LLM work."""
    try:
        writer = get_stream_writer()
    except RuntimeError:
        writer = None
    if writer is None:
        result = operation()
        return await result if isawaitable(result) else result

    async def report(status: str) -> None:
        result = writer({"kind": "node", "node": node, "status": status})
        if isawaitable(result):
            await result

    await report("running")
    try:
        result = operation()
        if isawaitable(result):
            result = await result
    except BaseException as error:
        if isinstance(error, Exception):
            await report("failed")
        raise
    await report("done")
    return result
