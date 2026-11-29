"""Progress reporting shared by BD agentic graphs and their nodes."""
from __future__ import annotations
import asyncio

from collections.abc import Awaitable, Callable
from inspect import isawaitable
from typing import Any

from langgraph.config import get_stream_writer
from langgraph.runtime import get_runtime


ProgressReporter = Callable[[dict[str, Any]], Any]


def mermaid_source(compiled_graph: Any) -> str:
    """Render the compiled graph's main topology as LangGraph Mermaid source."""
    return compiled_graph.get_graph().draw_mermaid()


def stream_progress_callback() -> ProgressReporter | None:
    """Return the active LangGraph custom-stream writer when one is available."""
    try:
        return get_stream_writer()
    except RuntimeError:
        return None


async def report(progress_callback: ProgressReporter | None, **event: Any) -> None:
    if progress_callback is None:
        return
    result = progress_callback(event)
    if isawaitable(result):
        await result


async def report_node_page_progress(
    progress_callback: ProgressReporter | None,
    node: str,
    completed_count: int,
    total_count: int,
    active_count: int,
) -> None:
    """Report page-level work for a graph node through the standard progress stream."""
    await report(
        progress_callback,
        kind = "node_page_progress",
        node = node,
        status = "running",
        completed_count = completed_count,
        total_count = total_count,
        active_count = active_count,
    )


async def report_node_work_plan(
    progress_callback: ProgressReporter | None,
    node: str,
    total_count: int,
) -> None:
    """Report the total number of work items a graph node will process."""
    await report(
        progress_callback,
        kind = "node_work_plan",
        node = node,
        total_count = total_count,
    )


async def report_node_item_progress(
    progress_callback: ProgressReporter | None,
    node: str,
    item_id: str,
    status: str,
    *,
    total_count: int | None = None,
) -> None:
    """Report one page, unit, chapter, or batch entering or leaving node work."""
    await report(
        progress_callback,
        kind = "node_item_progress",
        node = node,
        item_id = item_id,
        status = status,
        total_count = total_count,
    )


async def report_node_activity(
    progress_callback: ProgressReporter | None,
    node: str,
    current_task: str,
) -> None:
    """Report the active subtask for a long-running graph node."""
    await report(
        progress_callback,
        kind = "activity",
        node = node,
        current_task = current_task[:240],
    )


async def run_node(
    progress_callback: ProgressReporter | None,
    node: str,
    operation: Callable[[], dict | Awaitable[dict]],
    *,
    controls: Any | None = None,
) -> dict:
    """Run one graph node's work and report it as running, then done, or failed if it raises."""
    first_execution = True
    execution_id, execution_attempt = _node_execution_identity() if controls is not None else (None, 1)
    if controls is not None:
        async with controls.node_execution_lock:
            first_execution = controls.active_node_executions.get(node, 0) == 0
            controls.active_node_executions[node] = controls.active_node_executions.get(node, 0) + 1
            failed_executions = controls.failed_node_executions.setdefault(node, set())
            if first_execution and execution_attempt == 1:
                failed_executions.clear()
            elif execution_attempt > 1 and execution_id is not None:
                failed_executions.discard(execution_id)
            if not failed_executions:
                controls.failed_node_executions.pop(node, None)
    if first_execution:
        try:
            await report(progress_callback, kind = "node", node = node, status = "running")
        except BaseException:
            await _finish_node_execution(
                controls,
                node,
                execution_id,
                failed = False,
                cancelled = True,
            )
            raise

    async def finish(failed: bool, cancelled: bool = False) -> None:
        if controls is None:
            if first_execution and not cancelled:
                await report(
                    progress_callback,
                    kind = "node",
                    node = node,
                    status = "failed" if failed else "done",
                )
            return
        final_status = await _finish_node_execution(
            controls,
            node,
            execution_id,
            failed,
            cancelled,
        )
        if final_status is not None:
            await report(progress_callback, kind = "node", node = node, status = final_status)

    try:
        result = operation()
        if isawaitable(result):
            result = await result
    except BaseException as error:
        await finish(
            failed = isinstance(error, Exception),
            cancelled = not isinstance(error, Exception),
        )
        raise
    await finish(failed = False)
    return result


async def _finish_node_execution(
    controls: Any | None,
    node: str,
    execution_id: str | None,
    failed: bool,
    cancelled: bool = False,
) -> str | None:
    if controls is None:
        return "failed" if failed else None if cancelled else "done"
    async with controls.node_execution_lock:
        failed_executions = controls.failed_node_executions.setdefault(node, set())
        if failed:
            failed_executions.add(execution_id or "unknown")
        else:
            failed_executions.discard(execution_id or "unknown")
        remaining = controls.active_node_executions.get(node, 1) - 1
        if remaining > 0:
            controls.active_node_executions[node] = remaining
            return None
        controls.active_node_executions.pop(node, None)
        failed_executions = controls.failed_node_executions.pop(node, set())
        if failed_executions:
            return "failed"
        return None if cancelled else "done"


def _node_execution_identity() -> tuple[str | None, int]:
    """Return LangGraph's stable task ID and retry attempt for this node invocation."""
    try:
        execution_info = get_runtime().execution_info
    except RuntimeError:
        execution_info = None
    if execution_info is not None:
        return execution_info.task_id, execution_info.node_attempt
    try:
        task = asyncio.current_task()
    except RuntimeError:
        task = None
    return (f"async-task:{id(task)}" if task is not None else None), 1
