"""Runtime helpers for the processed-book retrieval-index graph."""

from __future__ import annotations
from . import entities

from collections.abc import Awaitable, Callable
import logging
from typing import Any


logger = logging.getLogger(__name__)


async def run_index_node(
    context: entities.ProcessedBookIndexDependencies,
    node: str,
    operation: Callable[[], dict[str, Any] | Awaitable[dict[str, Any]]],
    *,
    capture_failure: bool = False,
) -> dict[str, Any]:
    """Persist node lifecycle and propagate cancellation at safe node boundaries."""
    if await context.cancel_check():
        await context.progress_callback(node, "cancelled", None)
        raise RuntimeError("processed-book retrieval indexing was cancelled")
    await context.progress_callback(node, "running", None)
    try:
        result = operation()
        if hasattr(result, "__await__"):
            result = await result
        if await context.cancel_check():
            raise RuntimeError("processed-book retrieval indexing was cancelled")
    except Exception as error:
        try:
            cancelled = await context.cancel_check()
        except Exception:  # noqa: BLE001 — a failed cancel probe must not hide the original node error.
            cancelled = False
        await context.progress_callback(
            node, "cancelled" if cancelled else "failed", None
        )
        if capture_failure and not cancelled:
            logger.exception(
                "[bd-retrieval-index] %s store failed; allowing its sibling store to finish",
                node,
            )
            return {
                f"{node}_status": "failed",
                f"{node}_error": type(error).__name__,
            }
        raise
    await context.progress_callback(node, "done", result)
    if capture_failure:
        return {
            **result,
            f"{node}_status": "done",
            f"{node}_error": None,
        }
    return result
