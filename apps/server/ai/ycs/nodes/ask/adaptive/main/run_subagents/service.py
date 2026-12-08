"""Bounded, retrieval-only evidence fan-out for YCS Deep Ask."""

from __future__ import annotations
import ai, domains, infra
from . import params

import asyncio
import logging
import time

from langgraph.config import get_stream_writer


logger = logging.getLogger(__name__)


@infra.opentelemetry.service.node_tracer(
    prefix="coelhonexus.ycs.ask",
    workflow="coelhonexus.ycs.ask",
    stage="ask",
    span_prefix="coelhonexus.ycs.ask.node",
    state_attrs=lambda state: {
        "thread_id": state.get("thread_id") or "",
        "question.chars": len(state.get("question") or ""),
    },
)("deep_evidence")
async def retrieve_subquestion_evidence(
    payload: dict,
    retrievers,
) -> dict:
    """Retrieve citeable transcript passages for one Deep sub-question.

    Deep synthesis needs focused evidence from each planned question, not a
    separate full answer-generation and verification graph for every question.
    Keeping this path retrieval-only avoids multiplying grader/generator calls
    by the number of planned questions while preserving video citations.
    """
    sub_q = str(payload.get("sub_question") or "").strip()
    parent_q = str(payload.get("parent_question") or sub_q).strip()
    channel_ids = payload.get("channel_ids") or None
    route = str(payload.get("route") or "search")

    def result_item(
        *,
        answer: str,
        citations: list[dict] | None = None,
        sources: list[str] | None = None,
        error_kind: str = "",
    ) -> dict:
        return {
            "sub_question": sub_q,
            "answer": answer,
            "result_kind": "evidence",
            "citations": citations or [],
            # Retrieval produces evidence, not a verified answer. The
            # synthesizer labels the evidence state separately.
            "grounded": False,
            "retrieval_sources": sources or [],
            "error_kind": error_kind,
        }

    try:
        domains.settings.llm_counter.service.set_node(node="subagent_retrieve")
        documents, _ = await asyncio.wait_for(
            domains.ycs.ask.ai.retriever.service.retrieve_detailed(
                retrievers,
                sub_q,
                channel_ids,
                scope_query=parent_q,
            ),
            timeout=params.DEEP_EVIDENCE_RETRIEVE_TIMEOUT_S,
        )
    except TimeoutError:
        logger.warning(
            f"[ycs:ask:subagent] evidence retrieval timed out for "
            f"sub_q={sub_q[:80]!r} after "
            f"{int(params.DEEP_EVIDENCE_RETRIEVE_TIMEOUT_S)}s"
        )
        item = result_item(
            answer=(
                "_(this sub-question's transcript search timed out; "
                "no evidence was available for synthesis.)_"
            ),
            error_kind="timeout",
        )
    except Exception as error:  # noqa: BLE001 — keep sibling questions usable.
        logger.warning(
            f"[ycs:ask:subagent] evidence retrieval failed for "
            f"sub_q={sub_q[:80]!r}: {type(error).__name__}: {error}"
        )
        item = result_item(
            answer=(
                "_(this sub-question's transcript search failed; "
                "no evidence was available for synthesis.)_"
            ),
            error_kind="hard_error",
        )
    else:
        documents = documents or []
        citations = ai.ycs.nodes.ask.adaptive.main.format_citations.domain.format_evidence_citations(
            documents
        )[: params.DEEP_EVIDENCE_MAX_CITATIONS]
        sources = sorted(
            {
                str(
                    (getattr(document, "metadata", None) or {}).get("source", "unknown")
                )
                for document in documents
            }
        )
        domains.ycs.ask.ai.service.record_retrieved_docs(
            route=route,
            mode="deep",
            count=len(documents),
        )
        evidence = [
            "- "
            + str(citation.get("snippet") or "").replace("\n", " ").strip()
            + (
                f" [Channel: {citation.get('channel')}; "
                if citation.get("channel")
                else ""
            )
            + f"Video: {citation.get('title') or citation.get('video_id')}]"
            for citation in citations
            if citation.get("snippet")
        ]
        if evidence:
            item = result_item(
                answer="\n".join(evidence),
                citations=citations,
                sources=sources,
            )
        else:
            item = result_item(
                answer=(
                    "_(this sub-question found no citeable transcript "
                    "evidence in the selected videos.)_"
                ),
                sources=sources,
                error_kind="no_docs",
            )

    domains.ycs.ask.ai.service.record_subquestion(
        route=route,
        outcome=item["error_kind"] or "success",
    )
    return {"sub_results": [item]}


async def run_subagents_bounded(
    sub_questions: list[str],
    *,
    run_one,
    deadline_s: float,
    route: str = "search",
) -> dict:
    """Fan out `run_one(sub_q)` over every sub-question with an OUTER
    wall-clock deadline, instead of relying purely on LangGraph's
    `Send()`/superstep barrier for the join — confirmed (2026-09-16
    /sota-search) that LangGraph only advances a superstep once EVERY
    parallel branch reports back, with no native "proceed without
    stragglers" option. Left unbounded, a single degraded sub-question
    can hold the WHOLE DEEP response hostage for up to `run_subagent`'s
    documented worst case (~20.5 min) even though the other 4 finished
    in seconds — this is what turned a real run into a 15m46s response.

    Uses `asyncio.wait`, not `asyncio.wait_for` + `gather`: `wait_for`
    cancels the entire gather — every child task, including ones about
    to finish — the instant the deadline hits. `asyncio.wait` only
    reports back `done`/`pending`, so sub-questions that finished
    within budget keep their real answer; only the ones STILL running
    at the deadline get cancelled and a placeholder instead.

    Live progress (2026-09-16): each item is also emitted via
    `get_stream_writer()` the instant its task settles — not just in
    the bulk return at the end — so the SSE layer (`stream_mode=
    ["updates", "custom"]`) can flip that card `queued→done` in real
    time while siblings are still researching. Best-effort: no writer
    outside a streaming run (e.g. sync `ainvoke`) means a silent
    no-op, never a failure."""
    if not sub_questions:
        return {"sub_results": []}
    try:
        _writer = get_stream_writer()
    except Exception:
        _writer = None

    def _emit_live(item: dict) -> None:
        if _writer is None:
            return
        try:
            _writer({"sub_result": item})
        except Exception:
            pass

    def _item_from_done(t: asyncio.Task, q: str) -> dict:
        try:
            r = t.result()
            items = r.get("sub_results") or []
            if items:
                return items[0]
            raise ValueError("run_one returned no sub_results")
        except Exception as e:
            _ename = type(e).__name__
            logger.warning(
                f"[ycs:ask:subagent] bounded fan-out: sub_q={q[:60]!r} "
                f"raised {_ename}: {e}"
            )
            domains.ycs.ask.ai.service.record_subquestion(
                route=route, outcome="hard_error"
            )
            return {
                "sub_question": q,
                "answer": (f"_(this sub-question failed with an error: `{_ename}`.)_"),
                "citations": [],
                "grounded": False,
                "retrieval_sources": [],
                "error_kind": "hard_error",
            }

    sub_results: list[dict] = []
    remaining_tasks = {asyncio.ensure_future(run_one(q)): q for q in sub_questions}
    _start = time.monotonic()
    try:
        while remaining_tasks:
            _elapsed = time.monotonic() - _start
            _budget = deadline_s - _elapsed
            if _budget <= 0:
                break
            done, _pending = await asyncio.wait(
                remaining_tasks.keys(),
                timeout=_budget,
                return_when=asyncio.FIRST_COMPLETED,
            )
            if not done:
                break  # budget expired with nothing new settling
            for t in done:
                q = remaining_tasks.pop(t)
                item = _item_from_done(t, q)
                sub_results.append(item)
                _emit_live(item)
    except asyncio.CancelledError:
        # Stop button / client disconnect: the SSE generator cancels the
        # graph producer, which lands here. `asyncio.wait` does NOT cancel
        # the children itself — without this they keep burning rotator
        # slots for results nobody will read. Cancel + settle, re-raise.
        for t in remaining_tasks:
            t.cancel()
        await asyncio.gather(*remaining_tasks.keys(), return_exceptions=True)
        raise

    if remaining_tasks:
        logger.warning(
            f"[ycs:ask:subagent] bounded fan-out: {len(remaining_tasks)}/"
            f"{len(sub_questions)} sub-question(s) still running at "
            f"the {int(deadline_s)}s deadline — cancelling + "
            f"placeholding"
        )
        for t, q in list(remaining_tasks.items()):
            t.cancel()
            domains.ycs.ask.ai.service.record_subquestion(
                route=route, outcome="deadline"
            )
            item = {
                "sub_question": q,
                "answer": (
                    "_(this sub-question was still researching when "
                    "the overall research deadline was reached — the "
                    "other sub-questions below are complete. Re-asking "
                    "may give this one enough time, or land on a "
                    "faster rotator arm.)_"
                ),
                "citations": [],
                "grounded": False,
                "retrieval_sources": [],
                "error_kind": "deadline",
            }
            sub_results.append(item)
            _emit_live(item)
        # Let the cancellations actually settle before returning — an
        # un-awaited cancelled task keeps running in the background,
        # burning rotator slots for a result nobody will see.
        await asyncio.gather(*remaining_tasks.keys(), return_exceptions=True)

    return {"sub_results": sub_results}
