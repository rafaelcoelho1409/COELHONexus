"""YCS Ask application workflows, runtime builders, and cancellation helpers."""

from __future__ import annotations
import ai, domains, infra
from . import domain, keys, params, schemas

import asyncio, json, logging, time
from typing import Any

from fastapi import HTTPException, Request
from fastapi.responses import StreamingResponse


logger = logging.getLogger(__name__)
cancelled_turn_ids: set[int] = set()


async def mark_turn_cancelled(turn_id: int) -> None:
    cancelled_turn_ids.add(turn_id)
    try:
        async with infra.valkey.service.client(
            connect_timeout_s=params.CANCEL_VALKEY_TIMEOUT_S,
            op_timeout_s=params.CANCEL_VALKEY_TIMEOUT_S,
        ) as redis:
            await infra.valkey.service.set_flag(
                redis,
                keys.cancel_flag_key(turn_id),
                params.CANCEL_FLAG_TTL_S,
                error_label=f"[ycs:cancel] Valkey flag failed for turn_id={turn_id}",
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
    if turn_id in cancelled_turn_ids:
        return True
    if redis is None:
        return False
    return await infra.valkey.service.flag_is_set(redis, keys.cancel_flag_key(turn_id))


async def clear_turn_cancelled(
    turn_id: int | None,
    redis: infra.valkey.service.ValkeyClient | None = None,
) -> None:
    if turn_id is None:
        return
    cancelled_turn_ids.discard(turn_id)
    if redis is not None:
        await infra.valkey.service.clear_flag(redis, keys.cancel_flag_key(turn_id))
        return
    try:
        async with infra.valkey.service.client(
            connect_timeout_s=params.CANCEL_VALKEY_TIMEOUT_S,
            op_timeout_s=params.CANCEL_VALKEY_TIMEOUT_S,
        ) as client:
            await infra.valkey.service.clear_flag(client, keys.cancel_flag_key(turn_id))
    except Exception as error:
        logger.warning(
            f"[ycs:cancel] Valkey flag cleanup failed for turn_id={turn_id}: "
            f"{type(error).__name__}: {error}"
        )


async def _release_active_turn_lock(turn_id: int | None) -> None:
    if turn_id is None:
        return
    try:
        async with infra.valkey.service.client() as client:
            await client.delete(keys.active_turn_lock_key(turn_id))
    except Exception as error:
        logger.warning(
            f"[ycs:ask] active-turn lock cleanup failed for turn_id={turn_id}: "
            f"{type(error).__name__}: {error}"
        )


async def build_runtime_from_request(
    request: Request,
    *,
    checkpointer: Any | None = None,
):
    """Build the adaptive Ask runtime from request-scoped dependencies.

    The graph topology is reusable; models and retrieval services are passed
    through LangGraph's runtime context for each invocation. The chat model
    comes from `app.state.llm` (not a BYOK override).

    BYOK exclusive-override was dropped — routing one user key through a shared
    fallback defeats explicit provider choice; graph calls use the configured endpoint path."""
    app = request.app
    return domains.ycs.ask.ai.service.build_runtime(
        retrievers=app.state.ycs_retrievers,
        model=app.state.llm,
        neo4j_graph=app.state.neo4j_graph,
        fast_model=getattr(app.state, "llm_fast", None),
        checkpointer=checkpointer,
    )


def build_deprecated_llm_chain():
    """Backward-compat name kept for `main.py` lifespan importers."""
    return domains.settings.chat.service.build_chat_model(
        timeout_s=600.0,
    )


def build_fast_llm_chain():
    """Dedicated FAST-mode client (2026-09-15): short outputs only
    (2–5 sentences by prompt contract), so `max_tokens=350` bounds
    cost/latency tails. Timeout comfortably above direct_answer's
    90s node bound (the node governs, this is backstop)."""
    return domains.settings.chat.service.build_chat_model(
        timeout_s=120.0,
        max_tokens=350,
    )


async def search(
    payload: schemas.RAGSearchRequest,
    request: Request,
) -> dict:
    """Agentic RAG: cache check → history load → graph.ainvoke() → save turn → cache response."""
    if not payload.thread_id or payload.thread_id == "default":
        cached = await domains.ycs.ask.source.cache.service.get_cached_response(
            request.app.state.valkey_aio,
            payload.question,
            payload.force_mode,
        )
        if cached:
            cached["_from_cache"] = True
            return cached
    history = await domains.ycs.ask.source.conversation.service.get_history(
        request.app.state.pg_url,
        payload.thread_id,
    )
    turn_id = await domains.ycs.ask.source.conversation.service.insert_turn(
        request.app.state.pg_url,
        payload.thread_id,
        payload.question,
    )
    try:
        checkpointer = (
            infra.postgres.service.get_checkpointer() if turn_id is not None else None
        )
        runtime = await build_runtime_from_request(request, checkpointer=checkpointer)
    except Exception:
        if turn_id is not None:
            await domains.ycs.ask.source.conversation.service.delete_turn(
                request.app.state.pg_url,
                turn_id,
            )
        raise
    graph, graph_context = runtime.graph, runtime.context
    initial_state = {
        "question": payload.question,
        "thread_id": payload.thread_id
        or domains.ycs.ask.source.conversation.params.DEFAULT_THREAD_ID,
        "route": "search",
        "contextualized": False,
        "intent": "",
        "mode": "",
        "force_mode": payload.force_mode or "",
        "conversation_history": history,
        "channel_ids": payload.channel_ids or [],
        "generation": "",
        "citations": [],
        "grounded": False,
        "retrieval_sources": [],
        "retry_count": 0,
        "search_query": payload.question,
        "sub_questions": [],
        "sub_results": [],
        "research_plan": "",
        "confidence_score": 0.0,
    }
    config = {
        "configurable": {
            "thread_id": (
                domains.ycs.ask.source.conversation.keys.checkpoint_thread_id(turn_id)
                if turn_id is not None
                else payload.thread_id
            ),
            "max_retries": payload.max_retries,
        },
        "recursion_limit": 100,
    }
    try:
        _sess_id = payload.thread_id or "default"
        # 2026-09-15: every graph call runs under this thread key so the
        # per-conversation LLM-usage counter accumulates across nodes.
        # Sync + stream both set it; ingestion's extract_id path is
        # unchanged (different context altogether).
        domains.settings.llm_counter.service.set_context(
            ns="ycs", run_id=_sess_id
        )  # nodes tag themselves (set_node) before calling
        # 2026-09-16: pre-turn snapshot for the per-response usage badge
        # (see `_llm_diff_usage` below, mirroring the stream endpoint's
        # `_usage_before`/`_stamp_usage`).
        try:
            _usage_before = await domains.settings.llm_counter.service.read_counters(
                "ycs", _sess_id
            )
        except Exception:
            _usage_before = None
        _user_id = (payload.channel_ids or ["default"])[0]
        _trace_id = None  # captured inside the ask span; returned for /feedback
        t0 = time.monotonic()
        with (
            infra.langfuse.service.session(
                "coelhonexus.ycs.ask",
                session_id=_sess_id,
                user_id=_user_id,
                channel_id=_user_id,
            ),
            infra.opentelemetry.service.get_tracer().start_as_current_span(
                "coelhonexus.ycs.ask.run",
                attributes={
                    infra.langfuse.keys.KEEP: True,
                    infra.langfuse.keys.KIND: "workflow_root",
                    infra.langfuse.keys.TRACE_NAME: "coelhonexus.ycs.ask.run",
                    "coelhonexus.ycs.ask.route": "search",
                    "coelhonexus.ycs.ask.thread_id": _sess_id,
                    "coelhonexus.ycs.ask.question.chars": len(payload.question),
                    "coelhonexus.ycs.ask.force_mode": payload.force_mode or "",
                    "coelhonexus.ycs.ask.channel.count": len(payload.channel_ids or []),
                    infra.langfuse.keys.OBS_META_WORKFLOW: "coelhonexus.ycs.ask",
                },
            ),
        ):
            infra.langfuse.service.set_current_span_langfuse_io(
                input_data=domain.langfuse_ycs_input(
                    question=payload.question,
                    route="search",
                    force_mode=payload.force_mode or "",
                    channel_ids=list(payload.channel_ids or []),
                )
            )
            infra.langfuse.service.set_current_span_langfuse_trace_metadata(
                {
                    "pipeline": "coelhonexus.ycs.ask",
                    "route": "search",
                    "thread_id": _sess_id,
                    "channel_id": _user_id,
                    "force_mode": payload.force_mode or "",
                }
            )
            infra.langfuse.service.set_current_span_langfuse_observation_metadata(
                {
                    "route": "search",
                    "channel_count": len(payload.channel_ids or []),
                }
            )
            _trace_id = infra.opentelemetry.service.current_trace_id()
            try:
                _deadline = params.ASK_DEADLINE_S.get(
                    (payload.force_mode or "").lower(),
                    params.ASK_DEADLINE_DEFAULT_S,
                )
                with (
                    domains.settings.observability.service.langfuse_callback_scope(
                        config,
                        app="ycs",
                        feature="ask",
                    ) as invocation_config,
                    domains.settings.observability.service.langfuse_asset_scope("ycs"),
                ):
                    try:
                        result = await asyncio.wait_for(
                            graph.ainvoke(
                                initial_state,
                                config=invocation_config,
                                context=graph_context,
                            ),
                            timeout=_deadline,
                        )
                    except TimeoutError:
                        # Global deadline hit — one bounded fallback pass
                        # instead of grinding until the client disconnects.
                        _fb = await ai.ycs.nodes.ask.adaptive.main.generate.service.fallback_answer(
                            {
                                "question": payload.question,
                                "conversation_history": history,
                                "pre_grade_documents": [],
                                "documents": [],
                            },
                            request.app.state.llm,
                        )
                        result = {
                            "generation": _fb.get("generation", ""),
                            "mode": payload.force_mode or "standard",
                            "citations": _fb.get("citations", []),
                            "grounded": False,
                            "retrieval_sources": [],
                            "retry_count": 0,
                            "search_query": payload.question,
                            "_deadline_hit": True,
                        }
            except Exception as e:
                infra.langfuse.service.set_current_span_langfuse_io(
                    output_data=domain.langfuse_ycs_output(
                        status="error",
                        answer="",
                        mode=payload.force_mode or "unknown",
                        grounded=False,
                        citations=[],
                        error=str(e),
                    )
                )
                raise
            infra.langfuse.service.set_current_span_langfuse_io(
                output_data=domain.langfuse_ycs_output(
                    status="done",
                    answer=str(result.get("generation") or ""),
                    mode=str(result.get("mode") or payload.force_mode or "standard"),
                    grounded=bool(result.get("grounded")),
                    citations=list(result.get("citations") or []),
                    sub_questions=result.get("sub_questions"),
                    confidence_score=result.get("confidence_score"),
                )
            )
        domains.ycs.ask.ai.service.record_ask_run(
            route="search",
            mode=str(result.get("mode") or payload.force_mode or "standard"),
            outcome="deadline" if result.get("_deadline_hit") else "done",
            grounded=bool(result.get("grounded")),
            duration_s=max(time.monotonic() - t0, 0.0),
            citation_count=len(result.get("citations") or []),
        )
    except Exception as e:
        if turn_id is not None:
            try:
                await domains.ycs.ask.source.conversation.service.update_turn_answer(
                    request.app.state.pg_url,
                    turn_id,
                    "(pipeline failed before generating an answer)",
                    payload.force_mode or "",
                    thinking_state={"graph": {"status": "failed"}},
                )
            except Exception:
                logger.exception("[ycs:search] failed to persist interrupted turn")
        domains.ycs.ask.ai.service.record_ask_run(
            route="search",
            mode=payload.force_mode or "unknown",
            outcome="error",
            grounded=False,
        )
        raise HTTPException(
            status_code=500,
            detail=f"Agent error: {e!s}",
        )
    mode = result.get("mode", "standard")
    usage: dict = {"total": {}, "by_model": {}}
    if _usage_before is not None:
        try:
            usage = domains.settings.llm_counter.domain.diff_usage(
                _usage_before,
                await domains.settings.llm_counter.service.read_counters(
                    "ycs", _sess_id
                ),
            )
        except Exception:
            pass
    response = {
        "answer": result.get("generation", "No answer generated."),
        "mode": mode,
        "citations": result.get("citations", []),
        "grounded": result.get("grounded", False),
        "retrieval_sources": result.get("retrieval_sources", []),
        "retry_count": result.get("retry_count", 0),
        "search_query": result.get("search_query", payload.question),
        "usage": usage,
    }
    if _trace_id is not None:
        response["trace_id"] = _trace_id
    if mode == "deep":
        response["sub_questions"] = result.get("sub_questions", [])
        response["confidence_score"] = result.get("confidence_score", 0.0)
    if turn_id is None:
        await domains.ycs.ask.source.conversation.service.save_turn(
            request.app.state.pg_url,
            payload.thread_id,
            payload.question,
            response["answer"],
            mode,
        )
    else:
        await domains.ycs.ask.source.conversation.service.update_turn_answer(
            request.app.state.pg_url,
            turn_id,
            response["answer"],
            mode,
            thinking_state={"graph": {"status": "done"}},
        )
        response["turn_id"] = turn_id
        try:
            await infra.postgres.service.delete_checkpoint_thread(
                domains.ycs.ask.source.conversation.keys.checkpoint_thread_id(turn_id)
            )
        except Exception:
            logger.exception(
                "[ycs:search] completed checkpoint cleanup failed turn_id=%s",
                turn_id,
            )
    if not payload.thread_id or payload.thread_id == "default":
        await domains.ycs.ask.source.cache.service.cache_response(
            request.app.state.valkey_aio,
            payload.question,
            response,
            # 2026-09-15: key MUST be the read key (force_mode as given,
            # possibly None) — writing the resolved mode meant auto
            # requests (read key: question-only) never hit their own
            # writes (question+resolved-mode). The payload's internal
            # "mode" field still carries the resolved mode.
            mode=payload.force_mode,
        )
    return response


async def search_stream(
    payload: schemas.RAGSearchRequest,
    request: Request,
    *,
    resume_turn_id: int | None = None,
) -> StreamingResponse:
    """Streaming agentic RAG via SSE; one event per node completion; saves final answer to Postgres."""
    saved_turn = None
    if resume_turn_id is not None:
        saved_turn = (
            await domains.ycs.ask.source.conversation.service.get_turn_for_resume(
                request.app.state.pg_url,
                resume_turn_id,
            )
        )
        if saved_turn is None:
            raise HTTPException(status_code=404, detail="Ask turn not found")
        if saved_turn["thread_id"] != payload.thread_id:
            raise HTTPException(status_code=409, detail="Ask turn scope does not match")
    history = (
        []
        if resume_turn_id is not None
        else await domains.ycs.ask.source.conversation.service.get_history(
            request.app.state.pg_url,
            payload.thread_id,
        )
    )
    # Thread scope is frozen to the first turn's channel_ids; enforce server-side so hand-crafted POSTs can't bypass.
    locked_scope = (
        await domains.ycs.ask.source.conversation.service.get_thread_locked_scope(
            request.app.state.pg_url,
            payload.thread_id,
        )
    )
    effective_channel_ids = (
        locked_scope if locked_scope is not None else (list(payload.channel_ids or []))
    )
    if locked_scope is not None and set(locked_scope) != set(payload.channel_ids or []):
        logger.info(
            f"[ycs:stream] thread {payload.thread_id} scope is locked to "
            f"{locked_scope!r}; ignoring caller-supplied "
            f"channel_ids={payload.channel_ids!r}"
        )
    # 2026-09-15: stream-side answer cache (parity with sync `/search`).
    # Stateless turns only (same condition as sync), never a caller-
    # planned request. Hit → replay the cached answer as `generate` +
    # `end` frames (the frontend renders `generation` + `citations`
    # from any node event); the turn is still persisted to Postgres so
    # history stays consistent.
    if (
        resume_turn_id is None
        and (not payload.thread_id or payload.thread_id == "default")
        and not (payload.sub_questions or [])
    ):
        _hit = await domains.ycs.ask.source.cache.service.get_cached_response(
            request.app.state.valkey_aio,
            payload.question,
            payload.force_mode,
        )
        if _hit and _hit.get("answer"):

            async def _replay_cached():
                _hit_turn_id: int | None = None
                try:
                    _hit_turn_id = (
                        await domains.ycs.ask.source.conversation.service.insert_turn(
                            request.app.state.pg_url,
                            payload.thread_id,
                            payload.question,
                        )
                    )
                except Exception:
                    pass
                yield (
                    "data: "
                    + json.dumps({"node": "_meta", "turn_id": _hit_turn_id})
                    + "\n\n"
                )
                yield (
                    "data: "
                    + json.dumps(
                        {
                            "node": "generate",
                            "generation": _hit.get("answer", ""),
                            "mode": _hit.get("mode", "standard"),
                            "grounded": _hit.get("grounded", True),
                            "citations": _hit.get("citations", []),
                        }
                    )
                    + "\n\n"
                )
                if _hit_turn_id is not None:
                    try:
                        await domains.ycs.ask.source.conversation.service.update_turn_answer(
                            request.app.state.pg_url,
                            _hit_turn_id,
                            _hit.get("answer", ""),
                            _hit.get("mode") or "standard",
                            thinking_state={
                                "duration_ms": 0,
                                "cached": True,
                            },
                        )
                    except Exception:
                        pass
                yield (
                    "data: "
                    + json.dumps(
                        {
                            "node": "end",
                            "status": "complete",
                            "duration_ms": 0,
                        }
                    )
                    + "\n\n"
                )

            return StreamingResponse(
                _replay_cached(),
                media_type="text/event-stream",
            )

    turn_id: int | None = resume_turn_id
    if turn_id is None:
        try:
            turn_id = await domains.ycs.ask.source.conversation.service.insert_turn(
                request.app.state.pg_url,
                payload.thread_id,
                payload.question,
            )
        except Exception as e:
            logger.warning(
                f"[ycs:stream] turn placeholder insert failed: {type(e).__name__}: {e}"
            )

    if turn_id is not None:
        try:
            async with infra.valkey.service.client() as redis:
                acquired = await redis.set(
                    keys.active_turn_lock_key(turn_id),
                    "1",
                    ex=params.ACTIVE_TURN_LOCK_TTL_S,
                    nx=True,
                )
        except Exception as error:
            if resume_turn_id is None:
                await domains.ycs.ask.source.conversation.service.delete_turn(
                    request.app.state.pg_url,
                    turn_id,
                )
            raise HTTPException(
                status_code=503,
                detail="Ask execution coordination is unavailable",
            ) from error
        if not acquired:
            if resume_turn_id is None:
                await domains.ycs.ask.source.conversation.service.delete_turn(
                    request.app.state.pg_url,
                    turn_id,
                )
            raise HTTPException(
                status_code=409,
                detail=(
                    "This Ask turn is already running"
                    if resume_turn_id is None
                    else "This Ask turn is already being resumed"
                ),
            )

    try:
        checkpointer = (
            infra.postgres.service.get_checkpointer() if turn_id is not None else None
        )
        runtime = await build_runtime_from_request(request, checkpointer=checkpointer)
    except Exception:
        if turn_id is not None and resume_turn_id is None:
            await domains.ycs.ask.source.conversation.service.delete_turn(
                request.app.state.pg_url,
                turn_id,
            )
        if turn_id is not None:
            await _release_active_turn_lock(turn_id)
        raise
    graph, graph_context = runtime.graph, runtime.context
    initial_state = {
        "question": payload.question,
        "thread_id": payload.thread_id
        or domains.ycs.ask.source.conversation.params.DEFAULT_THREAD_ID,
        "route": "search_stream",
        "contextualized": False,
        "intent": "",
        "mode": "",
        "force_mode": payload.force_mode or "",
        "conversation_history": history,
        "channel_ids": effective_channel_ids,
        "generation": "",
        "citations": [],
        "grounded": False,
        "retrieval_sources": [],
        "retry_count": 0,
        "search_query": payload.question,
        "sub_questions": list(payload.sub_questions or []),
        "sub_results": [],
        "research_plan": "",
        "confidence_score": 0.0,
    }
    config = {
        "configurable": {
            "thread_id": (
                domains.ycs.ask.source.conversation.keys.checkpoint_thread_id(turn_id)
                if turn_id is not None
                else payload.thread_id
            ),
            "max_retries": payload.max_retries,
        },
        "recursion_limit": 100,
    }
    resume_state: dict = {}
    if resume_turn_id is not None:
        try:
            snapshot = await graph.aget_state(config)
            if not snapshot.next:
                raise HTTPException(
                    status_code=409,
                    detail="This Ask turn has no pending checkpoint to resume",
                )
            resume_state = dict(snapshot.values or {})
            initial_state = resume_state
        except Exception:
            await _release_active_turn_lock(resume_turn_id)
            raise

    _STAGE_ORDER = ["retrieve", "grade", "generate", "verify"]
    _NODE_STAGE_ACTION: dict[str, tuple[str, str]] = {
        "contextualize": ("retrieve", "Resolving prior context"),
        "classify_query": ("retrieve", "Classifying intent"),
        "retrieve": ("retrieve", "Searching transcripts"),
        "prepare_retrieval": ("retrieve", "Preparing transcript searches"),
        "elasticsearch": ("retrieve", "Searching Elasticsearch"),
        "qdrant": ("retrieve", "Searching Qdrant"),
        "neo4j": ("retrieve", "Searching Neo4j"),
        "fuse_evidence": ("retrieve", "Combining transcript evidence"),
        "rewrite_query": ("retrieve", "Refining query"),
        "plan_research": ("retrieve", "Planning sub-questions"),
        "web_search": ("retrieve", "Searching online sources"),
        "run_subagents": ("retrieve", "Researching sub-questions"),
        "run_subagent": ("retrieve", "Researching sub-question"),
        "grade_documents": ("grade", "Grading documents"),
        "direct_answer": ("generate", "Composing answer"),
        "run_standard": ("generate", "Running standard pipeline"),
        "generate": ("generate", "Writing answer"),
        "fallback_answer": ("generate", "Writing an answer from available context"),
        "synthesize": ("generate", "Synthesizing findings"),
        "check_hallucination": ("verify", "Verifying grounding"),
        "corroborate": ("verify", "Checking external support"),
        "format_citations": ("verify", "Formatting citations"),
        "critic": ("verify", "Assessing confidence"),
    }

    def _thinking_apply(state: dict, node_name: str, update: dict) -> dict:
        mode = str(update.get("mode", state.get("mode") or "standard")).casefold()
        mode_route = mode if mode in {"fast", "standard", "deep"} else "standard"
        graph = state.setdefault(
            "graph",
            {
                "route": "",
                "active_node": None,
                "active_nodes": [],
                "visited_nodes": [],
                "retrieval_sources": [],
                "retrieval_statuses": {},
                "status": "running",
            },
        )
        graph["active_node"] = node_name
        graph["status"] = "running"
        if node_name not in graph["visited_nodes"]:
            graph["visited_nodes"].append(node_name)
        if (
            update.get("intent") == "conversation"
            or update.get("route") == "conversation"
        ):
            graph["route"] = "conversation"
        elif (
            update.get("intent") == "external_search"
            or update.get("route") == "external_search"
        ):
            graph["route"] = "external_search"
        elif update.get("route") in {"fast", "standard", "deep"}:
            graph["route"] = update["route"]
        elif (update.get("intent") == "corpus" or update.get("mode")) and graph.get(
            "route"
        ) not in {"external_search", "conversation"}:
            graph["route"] = mode_route
        if node_name in {
            "retrieve",
            "retrieve_evidence",
            "prepare_retrieval",
            "elasticsearch",
            "qdrant",
            "neo4j",
            "fuse_evidence",
            "grade_documents",
            "rewrite_query",
            "generate",
            "check_hallucination",
            "fallback_answer",
            "corroborate",
            "format_citations",
        } and graph.get("route") not in {"external_search", "conversation"}:
            graph["route"] = mode_route
        sa = _NODE_STAGE_ACTION.get(node_name)
        if sa:
            stage, action = sa
            stage_idx = _STAGE_ORDER.index(stage)
            stages = state.setdefault("stages", {})
            for i, s in enumerate(_STAGE_ORDER):
                cur = stages.setdefault(s, {"status": "queued", "action": ""})
                if i < stage_idx:
                    cur["status"] = "done"
                    cur["action"] = ""
                elif i == stage_idx:
                    cur["status"] = "active"
                    cur["action"] = action
        if update.get("mode"):
            state["mode"] = update["mode"]
        if update.get("retrieval_sources") is not None:
            graph["retrieval_sources"] = list(update.get("retrieval_sources") or [])
        if update.get("retrieval_statuses") is not None:
            graph["retrieval_statuses"] = dict(update.get("retrieval_statuses") or {})
        if update.get("external_search_status") is not None:
            retrieval_statuses = graph.setdefault("retrieval_statuses", {})
            raw_status = str(update["external_search_status"]).casefold()
            normalized_status = (
                "ok"
                if raw_status in {"ok", "complete", "completed", "success", "available"}
                else "empty"
                if raw_status in {"empty", "no_results", "no_results_found"}
                else "skipped"
                if raw_status in {"not_requested", "skipped"}
                else "failed"
                if raw_status != "pending"
                else "pending"
            )
            retrieval_statuses.setdefault("web_search", normalized_status)
        if "sub_questions" in update:
            mode = str(update.get("mode", state.get("mode", ""))).casefold()
            sub_questions = update.get("sub_questions") or []
            if mode == "deep" and sub_questions:
                deep = state.get("deep")
                if not isinstance(deep, dict):
                    deep = {
                        "research_plan": "",
                        "sub_questions": [],
                        "confidence_score": None,
                    }
                    state["deep"] = deep
                deep["research_plan"] = update.get("research_plan") or deep.get(
                    "research_plan", ""
                )
                deep["sub_questions"] = [
                    {
                        "question": question,
                        "status": "queued",
                        "answer_preview": "",
                        "grounded": False,
                        "result_kind": "answer",
                        "citations": [],
                        "retrieval_sources": [],
                    }
                    for question in sub_questions
                ]
            else:
                state.pop("deep", None)
        if update.get("sub_results"):
            deep = state.get("deep")
            if isinstance(deep, dict) and isinstance(deep.get("sub_questions"), list):
                # 2026-09-16: mark EVERY item, not just [-1] — a bulk
                # `run_subagents` return carries N results in one update,
                # and custom per-finish events carry one each; either way
                # every listed question must flip, or cards silently stay
                # queued (observed live: only the last card flipped).
                for latest in update["sub_results"]:
                    if not isinstance(latest, dict):
                        continue
                    target = latest.get("sub_question", "") or ""
                    full_answer = latest.get("answer", "") or ""
                    if not full_answer.strip():
                        full_answer = (
                            "_(this sub-question completed but produced no answer.)_"
                        )
                    error_kind = latest.get("error_kind") or ""
                    result_status = (
                        "deadline"
                        if error_kind == "deadline"
                        else "empty"
                        if error_kind == "no_docs"
                        else "failed"
                        if error_kind
                        else "done"
                    )
                    for sq in deep["sub_questions"]:
                        if sq.get("question") == target:
                            sq["status"] = result_status
                            sq["answer"] = full_answer
                            sq["error_kind"] = error_kind
                            sq["answer_preview"] = full_answer[:200]
                            sq["grounded"] = bool(latest.get("grounded", False))
                            sq["result_kind"] = latest.get("result_kind") or "answer"
                            sq["citations"] = latest.get("citations") or []
                            sq["retrieval_sources"] = (
                                latest.get("retrieval_sources") or []
                            )
                            break
                # Piggyback on every sub_results event to keep the retrieve label updated (N/M done).
                stages = state.setdefault("stages", {})
                rs = stages.setdefault(
                    "retrieve",
                    {"status": "active", "action": ""},
                )
                settled = sum(
                    1
                    for sq in deep["sub_questions"]
                    if sq.get("status")
                    in {
                        "done",
                        "failed",
                        "deadline",
                        "empty",
                        "cancelled",
                    }
                )
                total = len(deep["sub_questions"])
                rs["status"] = "active"
                rs["action"] = f"Researching sub-questions ({settled}/{total} settled)"
        if update.get("confidence_score") is not None:
            deep = state.get("deep")
            if isinstance(deep, dict):
                deep["confidence_score"] = update["confidence_score"]
        return state

    def _thinking_finalize(state: dict, graph_status: str = "done") -> dict:
        """End-of-stream: all four stages → done, no active stage."""
        stages = state.setdefault("stages", {})
        for s in _STAGE_ORDER:
            cur = stages.setdefault(s, {"status": "done", "action": ""})
            cur["status"] = "done"
            cur["action"] = ""
        graph = state.setdefault("graph", {})
        graph.update(active_node=None, active_nodes=[], status=graph_status)
        deep = state.get("deep")
        if isinstance(deep, dict) and isinstance(deep.get("sub_questions"), list):
            for sub_question in deep["sub_questions"]:
                if (
                    not isinstance(sub_question, dict)
                    or sub_question.get("status") != "queued"
                ):
                    continue
                was_cancelled = graph_status == "cancelled"
                status = "cancelled" if was_cancelled else "failed"
                message = (
                    "The run was cancelled before this question received a retrieval result."
                    if was_cancelled
                    else "The run ended before this question received a retrieval result."
                )
                sub_question.update(
                    status=status,
                    error_kind="cancelled" if was_cancelled else "missing_result",
                    answer=message,
                    answer_preview=message[:200],
                )
        return state

    def _stamp_duration(state: dict, t_start: float) -> int:
        """Write elapsed ms into state["duration_ms"]; final stamp wins on retries."""
        ms = int((time.monotonic() - t_start) * 1000)
        state["duration_ms"] = ms
        return ms

    def _stamp_citations(state: dict, citations: list) -> None:
        """Fold citations into state so they survive in the JSONB column after SSE closes."""
        if isinstance(citations, list) and citations:
            state["citations"] = citations

    async def _stamp_usage(
        state: dict,
        thread_id: str,
        before: dict | None,
    ) -> None:
        """Diff live counters against the `before` snapshot taken at
        turn start and write the delta into state["usage"] — same
        JSONB-piggyback pattern as `_stamp_duration`/`_stamp_citations`
        so it survives in `thinking_state` with zero schema change and
        rides the SSE `end` frame for the live badge. Best-effort: a
        Valkey hiccup here must never fail an otherwise-successful turn."""
        if before is None:
            return
        try:
            after = await domains.settings.llm_counter.service.read_counters(
                "ycs", thread_id
            )
            state["usage"] = domains.settings.llm_counter.domain.diff_usage(
                before, after
            )
        except Exception as e:
            logger.warning(
                f"[ycs:stream] usage stamp failed thread_id={thread_id}: "
                f"{type(e).__name__}: {e}"
            )

    async def event_generator():
        _sess_id = (
            payload.thread_id
            or domains.ycs.ask.source.conversation.params.DEFAULT_THREAD_ID
        )
        _user_id = (effective_channel_ids or ["default"])[0]
        cancel_client = None
        # 2026-09-15: same thread-tagging as sync `/search` so the
        # conversation-level usage counter captures this stream too.
        domains.settings.llm_counter.service.set_context(ns="ycs", run_id=_sess_id)
        # 2026-09-16: pre-turn snapshot for the per-response usage badge
        # (`_stamp_usage` diffs against this at every terminal branch).
        # `None` on failure — `_stamp_usage` no-ops rather than stamping
        # a misleading delta off a missing baseline.
        try:
            _usage_before = await domains.settings.llm_counter.service.read_counters(
                "ycs", _sess_id
            )
        except Exception:
            _usage_before = None
        _session_cm = infra.langfuse.service.session(
            "coelhonexus.ycs.ask",
            session_id=_sess_id,
            user_id=_user_id,
            channel_id=_user_id,
        )
        _session_cm.__enter__()
        _span_cm = infra.opentelemetry.service.get_tracer().start_as_current_span(
            "coelhonexus.ycs.ask.stream.run",
            attributes={
                infra.langfuse.keys.KEEP: True,
                infra.langfuse.keys.KIND: "workflow_root",
                infra.langfuse.keys.TRACE_NAME: "coelhonexus.ycs.ask.stream.run",
                "coelhonexus.ycs.ask.route": "search_stream",
                "coelhonexus.ycs.ask.thread_id": _sess_id,
                "coelhonexus.ycs.ask.question.chars": len(payload.question),
                "coelhonexus.ycs.ask.force_mode": payload.force_mode or "",
                "coelhonexus.ycs.ask.channel.count": len(effective_channel_ids or []),
                infra.langfuse.keys.OBS_META_WORKFLOW: "coelhonexus.ycs.ask",
            },
        )
        _span_cm.__enter__()
        infra.langfuse.service.set_current_span_langfuse_io(
            input_data=domain.langfuse_ycs_input(
                question=payload.question,
                route="search_stream",
                force_mode=payload.force_mode or "",
                channel_ids=list(effective_channel_ids or []),
            )
        )
        infra.langfuse.service.set_current_span_langfuse_trace_metadata(
            {
                "pipeline": "coelhonexus.ycs.ask",
                "route": "search_stream",
                "thread_id": _sess_id,
                "channel_id": _user_id,
                "force_mode": payload.force_mode or "",
            }
        )
        infra.langfuse.service.set_current_span_langfuse_observation_metadata(
            {
                "route": "search_stream",
                "channel_count": len(effective_channel_ids or []),
            }
        )
        last_generation = str(resume_state.get("generation") or "")
        last_mode = str(resume_state.get("mode") or "")
        last_citations: list = list(resume_state.get("citations") or [])
        last_grounded = bool(resume_state.get("grounded"))
        t_run_start = time.monotonic()
        last_persist_t = t_run_start
        first_persist_done = False
        thinking_state: dict = dict((saved_turn or {}).get("thinking_state") or {})
        if not thinking_state:
            thinking_state = {
                "stages": {
                    "retrieve": {
                        "status": "active",
                        "action": (
                            "Resolving prior context"
                            if history
                            else "Classifying intent"
                        ),
                    },
                    "grade": {"status": "queued", "action": ""},
                    "generate": {"status": "queued", "action": ""},
                    "verify": {"status": "queued", "action": ""},
                },
                "mode": "",
                "channel_ids": list(effective_channel_ids),
                "graph": {
                    "route": "",
                    "active_node": "plan_research",
                    "active_nodes": ["plan_research"],
                    "visited_nodes": [],
                    "retrieval_sources": [],
                    "status": "running",
                },
            }
        if saved_turn is not None:
            graph_snapshot = thinking_state.setdefault("graph", {})
            graph_snapshot.update(status="running")
        cancelled = False
        stalled = False
        deadline_hit = False
        producer_task: asyncio.Task | None = None
        producer_cleanup_started = False

        async def _stop_graph_producer() -> None:
            nonlocal producer_cleanup_started
            task = producer_task
            if producer_cleanup_started or task is None:
                return
            if not task.done():
                task.cancel()
            try:
                await asyncio.wait_for(
                    asyncio.gather(task, return_exceptions=True),
                    timeout=5.0,
                )
            except TimeoutError:
                logger.warning(
                    f"[ycs:stream] graph producer cleanup timed out "
                    f"on turn_id={turn_id}"
                )
            producer_cleanup_started = True

        # 2026-09-15 stream-side global deadline (parity with sync
        # `/search`'s per-mode table): the silence watchdog below only
        # catches a hung producer — a grinding producer (events flowing,
        # no progress) needs a wall-clock bound too.
        _stream_deadline_s = params.ASK_DEADLINE_S.get(
            (payload.force_mode or "").lower(),
            params.ASK_DEADLINE_DEFAULT_S,
        )
        # Heartbeat in the main loop, not a background task — CancelledError would silently kill a background coroutine.
        # DEEP sub-agents yield zero parent events for 5-15 min; ticks prevent false stall detection.
        hb_seq = 0
        heartbeats_since_event = 0
        _MAX_HEARTBEATS_BEFORE_WATCHDOG = int(
            params.LANGGRAPH_WATCHDOG_S / params.STREAM_PERSIST_INTERVAL_S
        )
        try:
            try:
                cancel_client = infra.valkey.service.new_valkey(
                    connect_timeout_s=params.CANCEL_VALKEY_TIMEOUT_S,
                    op_timeout_s=params.CANCEL_VALKEY_TIMEOUT_S,
                )
            except Exception as error:
                logger.warning(
                    f"[ycs:stream] Valkey cancellation polling unavailable: "
                    f"{type(error).__name__}: {error}"
                )
            if turn_id is not None:
                yield (
                    "data: "
                    + json.dumps({"node": "_meta", "turn_id": turn_id})
                    + "\n\n"
                )
            # Producer/consumer split: wait_for on the queue, not on __anext__ directly —
            # wait_for cancels the inner coroutine on timeout, which closes the async generator early.
            event_queue: asyncio.Queue = asyncio.Queue(maxsize=1)

            async def _producer_stream():
                try:
                    with (
                        infra.langfuse.service.session(
                            "coelhonexus.ycs.ask",
                            session_id=_sess_id,
                            user_id=_user_id,
                            channel_id=_user_id,
                        ),
                        domains.settings.observability.service.langfuse_asset_scope(
                            "ycs"
                        ),
                        domains.settings.observability.service.langfuse_callback_scope(
                            config,
                            app="ycs",
                            feature="ask",
                        ) as invocation_config,
                    ):
                        # 2026-09-16: ["updates","custom"] — "updates" carries
                        # the per-node patches as before; "custom" carries
                        # per-sub-question live finishes from
                        # `run_subagents_bounded`'s stream writer (one card
                        # flip per finish, while siblings still run). With
                        # a mode list, astream yields (mode, payload)
                        # tuples instead of bare update dicts.
                        async for ev in graph.astream(
                            None if resume_turn_id is not None else initial_state,
                            config=invocation_config,
                            context=graph_context,
                            stream_mode=["updates", "custom"],
                        ):
                            if (
                                isinstance(ev, tuple)
                                and len(ev) == 2
                                and ev[0] in ("updates", "custom")
                            ):
                                _mode, _payload = ev
                                if _mode == "custom":
                                    await event_queue.put(("custom", _payload))
                                else:
                                    await event_queue.put(("event", _payload))
                            else:
                                await event_queue.put(("event", ev))
                        await event_queue.put(("done", None))
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    try:
                        await event_queue.put(("error", e))
                    except Exception:
                        pass

            producer_task = asyncio.create_task(_producer_stream())
            try:
                while True:
                    if await is_turn_cancelled(turn_id, cancel_client):
                        cancelled = True
                        break
                    if await request.is_disconnected():
                        cancelled = True
                        break
                    if (time.monotonic() - t_run_start) > _stream_deadline_s:
                        logger.warning(
                            f"[ycs:stream] deadline: "
                            f"{int(_stream_deadline_s)}s wall exceeded on "
                            f"turn_id={turn_id} — finalizing with partial "
                            f"content instead of grinding."
                        )
                        deadline_hit = True
                        break
                    try:
                        kind, queue_payload = await asyncio.wait_for(
                            event_queue.get(),
                            timeout=params.STREAM_PERSIST_INTERVAL_S,
                        )
                    except TimeoutError:
                        heartbeats_since_event += 1
                        if heartbeats_since_event >= _MAX_HEARTBEATS_BEFORE_WATCHDOG:
                            logger.warning(
                                f"[ycs:stream] watchdog: no LangGraph "
                                f"event for {int(params.LANGGRAPH_WATCHDOG_S)}s "
                                f"on turn_id={turn_id} — assuming a "
                                f"node hung silently inside the graph. "
                                f"Bailing."
                            )
                            stalled = True
                            break
                        if turn_id is not None:
                            hb_seq += 1
                            try:
                                snap = dict(thinking_state)
                                snap["_seq"] = hb_seq
                                await asyncio.wait_for(
                                    domains.ycs.ask.source.conversation.service.update_turn_answer(
                                        request.app.state.pg_url,
                                        turn_id,
                                        last_generation,
                                        last_mode,
                                        thinking_state=snap,
                                    ),
                                    timeout=params.PERSIST_TIMEOUT_S,
                                )
                            except (TimeoutError, Exception) as e:
                                logger.warning(
                                    f"[ycs:stream] heartbeat persist "
                                    f"failed: {type(e).__name__}: {e}"
                                )
                        # SSE comment frame keeps the connection alive while
                        # a slow graph node is still working; do not restart it.
                        yield f": heartbeat {hb_seq}\n\n"
                        continue
                    if kind == "done":
                        break
                    if kind == "error":
                        raise queue_payload  # propagate to outer except
                    if kind == "custom":
                        if (
                            isinstance(queue_payload, dict)
                            and queue_payload.get("kind") == "node"
                        ):
                            # Keep parallel retrieval branches live until each
                            # branch emits its own completion event.
                            node_status = queue_payload.get("status")
                            if node_status not in {"running", "done", "failed"}:
                                continue
                            node_name = queue_payload.get("node")
                            if not isinstance(node_name, str) or not node_name:
                                continue
                            thinking_state = _thinking_apply(
                                thinking_state,
                                node_name,
                                {},
                            )
                            graph_state = thinking_state.setdefault("graph", {})
                            active_nodes = list(graph_state.get("active_nodes") or [])
                            if node_status == "running":
                                if node_name not in active_nodes:
                                    active_nodes.append(node_name)
                                graph_state["active_node"] = node_name
                            else:
                                active_nodes = [
                                    item for item in active_nodes if item != node_name
                                ]
                                graph_state["active_node"] = (
                                    active_nodes[-1] if active_nodes else None
                                )
                            graph_state["active_nodes"] = active_nodes
                            progress_update = domain.serialize_update(node_name, {})
                            progress_update["node_status"] = node_status
                            progress_update["graph"] = thinking_state.get("graph")
                            yield f"data: {json.dumps(progress_update)}\n\n"
                            continue
                        # 2026-09-16: live per-finish from
                        # `run_subagents_bounded`'s stream writer —
                        # normalize to the same {"run_subagent":
                        # {"sub_results": [...]}} shape the updates path
                        # already handles, so thinking/persist/serialize
                        # stay in one place. Malformed customs are
                        # skipped, never fatal.
                        _item = (
                            queue_payload.get("sub_result")
                            if isinstance(queue_payload, dict)
                            else None
                        )
                        if not isinstance(_item, dict):
                            continue
                        queue_payload = {"run_subagent": {"sub_results": [_item]}}
                        kind = "event"
                    # kind == "event"
                    event = queue_payload
                    heartbeats_since_event = 0
                    for node_name, update in event.items():
                        if not isinstance(update, dict):
                            yield f"data: {json.dumps({'node': node_name})}\n\n"
                            continue
                        if update.get("generation"):
                            last_generation = update["generation"]
                        if update.get("mode"):
                            last_mode = update["mode"]
                        if isinstance(update.get("citations"), list):
                            last_citations = update["citations"]
                        if update.get("grounded") is not None:
                            last_grounded = bool(update.get("grounded"))
                        thinking_state = _thinking_apply(
                            thinking_state,
                            node_name,
                            update,
                        )
                        graph_state = thinking_state.setdefault("graph", {})
                        active_nodes = [
                            item
                            for item in (graph_state.get("active_nodes") or [])
                            if item != node_name
                        ]
                        graph_state["active_nodes"] = active_nodes
                        graph_state["active_node"] = (
                            active_nodes[-1] if active_nodes else None
                        )
                        serializable_update = domain.serialize_update(
                            node_name,
                            update,
                        )
                        serializable_update["graph"] = thinking_state.get("graph")
                        yield (f"data: {json.dumps(serializable_update)}\n\n")
                        now_t = time.monotonic()
                        should_persist = turn_id is not None and (
                            not first_persist_done
                            or now_t - last_persist_t
                            >= params.STREAM_PERSIST_INTERVAL_S
                        )
                        if should_persist:
                            try:
                                await asyncio.wait_for(
                                    domains.ycs.ask.source.conversation.service.update_turn_answer(
                                        request.app.state.pg_url,
                                        turn_id,
                                        last_generation,
                                        last_mode,
                                        thinking_state=thinking_state,
                                    ),
                                    timeout=params.PERSIST_TIMEOUT_S,
                                )
                                last_persist_t = now_t
                                first_persist_done = True
                            except (TimeoutError, Exception) as e:
                                logger.warning(
                                    f"[ycs:stream] incremental persist "
                                    f"failed: {type(e).__name__}: {e}"
                                )
                if cancelled or deadline_hit or stalled:
                    await _stop_graph_producer()
                if cancelled:
                    if turn_id is not None:
                        try:
                            await infra.postgres.service.delete_checkpoint_thread(
                                domains.ycs.ask.source.conversation.keys.checkpoint_thread_id(
                                    turn_id
                                )
                            )
                        except Exception:
                            logger.exception(
                                "[ycs:stream] cancelled checkpoint cleanup failed "
                                "turn_id=%s",
                                turn_id,
                            )
                    logger.info(f"[ycs:stream] cancelled mid-flight turn_id={turn_id}")
                    domains.ycs.ask.ai.service.record_ask_run(
                        route="search_stream",
                        mode=last_mode or payload.force_mode or "unknown",
                        outcome="cancelled",
                        grounded=last_grounded,
                        duration_s=max(time.monotonic() - t_run_start, 0.0),
                        citation_count=len(last_citations),
                    )
                    infra.langfuse.service.set_current_span_langfuse_io(
                        output_data=domain.langfuse_ycs_output(
                            status="cancelled",
                            answer=last_generation,
                            mode=last_mode or payload.force_mode or "unknown",
                            grounded=last_grounded,
                            citations=last_citations,
                        )
                    )
                    yield (
                        "data: "
                        + json.dumps({"node": "end", "status": "cancelled"})
                        + "\n\n"
                    )
                elif deadline_hit:
                    # 2026-09-15/16: global deadline expired. Run ONE
                    # bounded fallback pass (general knowledge + whatever
                    # was asked) when nothing was generated yet — mirrors
                    # the sync `/search` deadline path — instead of a
                    # canned "(partial...)" placeholder over real work.
                    # (Fixed 2026-09-16: this used to be shadowed by a
                    # second, unreachable `elif deadline_hit:` further
                    # down that actually ran this fallback call — the
                    # live branch only ever inserted the placeholder
                    # text below. Merged into one branch.)
                    if not last_generation:
                        try:
                            _fb = await ai.ycs.nodes.ask.adaptive.main.generate.service.fallback_answer(
                                {
                                    "question": payload.question,
                                    "conversation_history": history,
                                    "pre_grade_documents": [],
                                    "documents": [],
                                },
                                request.app.state.llm,
                            )
                            last_generation = _fb.get("generation", "")
                            last_citations = _fb.get("citations", [])
                            last_mode = payload.force_mode or "standard"
                            last_grounded = False
                            yield (
                                "data: "
                                + json.dumps(
                                    {
                                        "node": "fallback_answer",
                                        "generation": last_generation,
                                        "citations": last_citations,
                                        "grounded": last_grounded,
                                    }
                                )
                                + "\n\n"
                            )
                        except Exception as e:
                            logger.warning(
                                f"[ycs:stream] deadline fallback failed: "
                                f"{type(e).__name__}: {e}"
                            )
                            last_generation = (
                                f"(no response — pipeline exceeded "
                                f"{int(_stream_deadline_s)}s deadline. Please retry.)"
                            )
                    if turn_id is not None:
                        try:
                            thinking_state = _thinking_finalize(
                                thinking_state, "failed"
                            )
                            _stamp_duration(thinking_state, t_run_start)
                            await _stamp_usage(
                                thinking_state,
                                _sess_id,
                                _usage_before,
                            )
                            _stamp_citations(thinking_state, last_citations)
                            await asyncio.wait_for(
                                domains.ycs.ask.source.conversation.service.update_turn_answer(
                                    request.app.state.pg_url,
                                    turn_id,
                                    last_generation,
                                    last_mode,
                                    thinking_state=thinking_state,
                                ),
                                timeout=params.PERSIST_TIMEOUT_S,
                            )
                        except (TimeoutError, Exception) as e:
                            logger.warning(
                                f"[ycs:stream] deadline finalize failed: "
                                f"{type(e).__name__}: {e}"
                            )
                    domains.ycs.ask.ai.service.record_ask_run(
                        route="search_stream",
                        mode=last_mode or payload.force_mode or "unknown",
                        outcome="deadline",
                        grounded=last_grounded,
                        duration_s=max(time.monotonic() - t_run_start, 0.0),
                        citation_count=len(last_citations),
                    )
                    infra.langfuse.service.set_current_span_langfuse_io(
                        output_data=domain.langfuse_ycs_output(
                            status="done",
                            answer=last_generation,
                            mode=last_mode or payload.force_mode or "unknown",
                            grounded=last_grounded,
                            citations=last_citations,
                            sub_questions=(
                                (thinking_state.get("deep") or {}).get("sub_questions")
                                if isinstance(thinking_state.get("deep"), dict)
                                else None
                            ),
                            confidence_score=(
                                (thinking_state.get("deep") or {}).get(
                                    "confidence_score"
                                )
                                if isinstance(thinking_state.get("deep"), dict)
                                else None
                            ),
                        )
                    )
                    yield (
                        "data: "
                        + json.dumps(
                            {
                                "node": "end",
                                "status": "deadline",
                                "graph": thinking_state.get("graph"),
                                "duration_ms": thinking_state.get("duration_ms"),
                                "usage": thinking_state.get("usage"),
                            }
                        )
                        + "\n\n"
                    )
                elif stalled:
                    sentinel = (
                        "(no response — pipeline stalled after "
                        f"{int(params.LANGGRAPH_WATCHDOG_S / 60)} min "
                        "of silence. A node hung without a "
                        "timeout; expand Thinking to see the "
                        "last reachable step.)"
                    )
                    if turn_id is not None:
                        try:
                            thinking_state = _thinking_finalize(
                                thinking_state, "failed"
                            )
                            _stamp_duration(thinking_state, t_run_start)
                            await _stamp_usage(
                                thinking_state,
                                _sess_id,
                                _usage_before,
                            )
                            _stamp_citations(thinking_state, last_citations)
                            await asyncio.wait_for(
                                domains.ycs.ask.source.conversation.service.update_turn_answer(
                                    request.app.state.pg_url,
                                    turn_id,
                                    sentinel,
                                    last_mode,
                                    thinking_state=thinking_state,
                                ),
                                timeout=params.PERSIST_TIMEOUT_S,
                            )
                        except (TimeoutError, Exception) as e:
                            logger.warning(
                                f"[ycs:stream] watchdog finalize "
                                f"failed: {type(e).__name__}: {e}"
                            )
                    domains.ycs.ask.ai.service.record_ask_run(
                        route="search_stream",
                        mode=last_mode or payload.force_mode or "unknown",
                        outcome="stalled",
                        grounded=last_grounded,
                        duration_s=max(time.monotonic() - t_run_start, 0.0),
                        citation_count=len(last_citations),
                    )
                    infra.langfuse.service.set_current_span_langfuse_io(
                        output_data=domain.langfuse_ycs_output(
                            status="stalled",
                            answer=sentinel,
                            mode=last_mode or payload.force_mode or "unknown",
                            grounded=last_grounded,
                            citations=last_citations,
                        )
                    )
                    yield (
                        "data: "
                        + json.dumps(
                            {
                                "node": "end",
                                "status": "stalled",
                                "graph": thinking_state.get("graph"),
                                "duration_ms": thinking_state.get("duration_ms"),
                                "usage": thinking_state.get("usage"),
                            }
                        )
                        + "\n\n"
                    )
                else:
                    if turn_id is not None and last_generation:
                        final_persisted = False
                        try:
                            thinking_state = _thinking_finalize(thinking_state, "done")
                            _stamp_duration(thinking_state, t_run_start)
                            await _stamp_usage(
                                thinking_state,
                                _sess_id,
                                _usage_before,
                            )
                            _stamp_citations(thinking_state, last_citations)
                            await asyncio.wait_for(
                                domains.ycs.ask.source.conversation.service.update_turn_answer(
                                    request.app.state.pg_url,
                                    turn_id,
                                    last_generation,
                                    last_mode,
                                    thinking_state=thinking_state,
                                ),
                                timeout=params.PERSIST_TIMEOUT_S,
                            )
                            final_persisted = True
                        except (TimeoutError, Exception) as e:
                            logger.warning(
                                f"[ycs:stream] final persist failed: "
                                f"{type(e).__name__}: {e}"
                            )
                        if final_persisted:
                            try:
                                await infra.postgres.service.delete_checkpoint_thread(
                                    domains.ycs.ask.source.conversation.keys.checkpoint_thread_id(
                                        turn_id
                                    )
                                )
                            except Exception:
                                logger.exception(
                                    "[ycs:stream] completed checkpoint cleanup failed "
                                    "turn_id=%s",
                                    turn_id,
                                )
                    elif turn_id is not None and not last_generation:
                        try:
                            thinking_state = _thinking_finalize(
                                thinking_state, "failed"
                            )
                            _stamp_duration(thinking_state, t_run_start)
                            await _stamp_usage(
                                thinking_state,
                                _sess_id,
                                _usage_before,
                            )
                            _stamp_citations(thinking_state, last_citations)
                            await asyncio.wait_for(
                                domains.ycs.ask.source.conversation.service.update_turn_answer(
                                    request.app.state.pg_url,
                                    turn_id,
                                    "(no response — see Thinking for pipeline status)",
                                    last_mode,
                                    thinking_state=thinking_state,
                                ),
                                timeout=params.PERSIST_TIMEOUT_S,
                            )
                        except (TimeoutError, Exception) as e:
                            logger.warning(
                                f"[ycs:stream] no-generation finalize "
                                f"failed: {type(e).__name__}: {e}"
                            )
                    domains.ycs.ask.ai.service.record_ask_run(
                        route="search_stream",
                        mode=last_mode or payload.force_mode or "unknown",
                        outcome="done",
                        grounded=last_grounded,
                        duration_s=max(time.monotonic() - t_run_start, 0.0),
                        citation_count=len(last_citations),
                    )
                    # 2026-09-15: stream-side cache write (read lives at
                    # the top of this endpoint + in sync `/search`). Same
                    # stateless-only rule; key uses force_mode as given
                    # (see the sync-write comment for why resolved mode
                    # must NOT be the key).
                    if (
                        (not payload.thread_id or payload.thread_id == "default")
                        and not (payload.sub_questions or [])
                        and last_generation
                    ):
                        await domains.ycs.ask.source.cache.service.cache_response(
                            request.app.state.valkey_aio,
                            payload.question,
                            {
                                "answer": last_generation,
                                "mode": last_mode or "standard",
                                "citations": last_citations,
                                "grounded": last_grounded,
                                "retrieval_sources": [],
                            },
                            mode=payload.force_mode,
                        )
                    final_answer = (
                        last_generation
                        if last_generation
                        else "(no response — see Thinking for pipeline status)"
                    )
                    infra.langfuse.service.set_current_span_langfuse_io(
                        output_data=domain.langfuse_ycs_output(
                            status="done",
                            answer=final_answer,
                            mode=last_mode or payload.force_mode or "unknown",
                            grounded=last_grounded,
                            citations=last_citations,
                            sub_questions=(
                                (thinking_state.get("deep") or {}).get("sub_questions")
                                if isinstance(thinking_state.get("deep"), dict)
                                else None
                            ),
                            confidence_score=(
                                (thinking_state.get("deep") or {}).get(
                                    "confidence_score"
                                )
                                if isinstance(thinking_state.get("deep"), dict)
                                else None
                            ),
                        )
                    )
                    yield (
                        "data: "
                        + json.dumps(
                            {
                                "node": "end",
                                "status": "complete",
                                "graph": thinking_state.get("graph"),
                                "duration_ms": thinking_state.get("duration_ms"),
                                "usage": thinking_state.get("usage"),
                            }
                        )
                        + "\n\n"
                    )
            finally:
                await _stop_graph_producer()
        except asyncio.CancelledError:
            # await re-raises immediately in CancelledError context — detached task lets PG write complete after generator returns.
            logger.info(
                f"[ycs:stream] cancelled (client disconnect) "
                f"turn_id={turn_id} — scheduling sentinel persist and re-raising"
            )
            domains.ycs.ask.ai.service.record_ask_run(
                route="search_stream",
                mode=last_mode or payload.force_mode or "unknown",
                outcome="client_disconnect",
                grounded=last_grounded,
                duration_s=max(time.monotonic() - t_run_start, 0.0),
                citation_count=len(last_citations),
            )
            infra.langfuse.service.set_current_span_langfuse_io(
                output_data=domain.langfuse_ycs_output(
                    status="client_disconnect",
                    answer=last_generation,
                    mode=last_mode or payload.force_mode or "unknown",
                    grounded=last_grounded,
                    citations=last_citations,
                )
            )
            if turn_id is not None:
                thinking_state_snapshot = _thinking_finalize(thinking_state, "failed")
                _stamp_duration(thinking_state_snapshot, t_run_start)
                _stamp_citations(thinking_state_snapshot, last_citations)
                answer_text = (
                    last_generation
                    or "(stream interrupted — the SSE connection "
                    "dropped before the answer landed (browser "
                    "refresh, network blip, or backend restart). "
                    "Re-ask the question to start fresh.)"
                )

                async def _persist_cancellation_sentinel(
                    pg_url: str,
                    tid: int,
                    answer: str,
                    mode: str,
                    state_snapshot: dict,
                ):
                    try:
                        await asyncio.wait_for(
                            domains.ycs.ask.source.conversation.service.update_turn_answer(
                                pg_url,
                                tid,
                                answer,
                                mode,
                                thinking_state=state_snapshot,
                            ),
                            timeout=5.0,
                        )
                    except BaseException as exc:
                        logger.warning(
                            f"[ycs:stream] cancellation sentinel "
                            f"persist failed for turn_id={tid}: "
                            f"{type(exc).__name__}: {exc}"
                        )

                asyncio.create_task(
                    _persist_cancellation_sentinel(
                        request.app.state.pg_url,
                        turn_id,
                        answer_text,
                        last_mode,
                        thinking_state_snapshot,
                    )
                )
            raise
        except Exception as e:
            thinking_state.setdefault("graph", {}).update(
                active_node=None, status="failed"
            )
            if turn_id is not None:
                try:
                    if last_generation:
                        _stamp_duration(thinking_state, t_run_start)
                        _stamp_citations(thinking_state, last_citations)
                        await _stamp_usage(
                            thinking_state,
                            _sess_id,
                            _usage_before,
                        )
                        await domains.ycs.ask.source.conversation.service.update_turn_answer(
                            request.app.state.pg_url,
                            turn_id,
                            last_generation,
                            last_mode,
                            thinking_state=thinking_state,
                        )
                    else:
                        await domains.ycs.ask.source.conversation.service.update_turn_answer(
                            request.app.state.pg_url,
                            turn_id,
                            "(pipeline failed before generating an answer)",
                            last_mode,
                            thinking_state=thinking_state,
                        )
                except Exception:
                    pass
            domains.ycs.ask.ai.service.record_ask_run(
                route="search_stream",
                mode=last_mode or payload.force_mode or "unknown",
                outcome="error",
                grounded=last_grounded,
                duration_s=max(time.monotonic() - t_run_start, 0.0),
                citation_count=len(last_citations),
            )
            infra.langfuse.service.set_current_span_langfuse_io(
                output_data=domain.langfuse_ycs_output(
                    status="error",
                    answer=last_generation,
                    mode=last_mode or payload.force_mode or "unknown",
                    grounded=last_grounded,
                    citations=last_citations,
                    error=str(e),
                )
            )
            yield (
                "data: "
                + json.dumps(
                    {
                        "node": "error",
                        "error": str(e),
                        "duration_ms": thinking_state.get("duration_ms"),
                        "usage": thinking_state.get("usage"),
                    }
                )
                + "\n\n"
            )
        finally:
            await _stop_graph_producer()
            await _release_active_turn_lock(turn_id)
            try:
                _span_cm.__exit__(None, None, None)
            except Exception:
                pass
            try:
                _session_cm.__exit__(None, None, None)
            except Exception:
                pass
            await clear_turn_cancelled(turn_id, cancel_client)
            if cancel_client is not None:
                try:
                    await cancel_client.aclose()
                except Exception:
                    pass

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
        },
    )


async def resume_turn(turn_id: int, request: Request) -> StreamingResponse:
    await domains.ycs.ask.source.conversation.service.ensure_table()
    saved_turn = await domains.ycs.ask.source.conversation.service.get_turn_for_resume(
        request.app.state.pg_url,
        turn_id,
    )
    if saved_turn is None:
        raise HTTPException(status_code=404, detail="Ask turn not found")
    snapshot = saved_turn.get("thinking_state") or {}
    sub_questions = domain.resume_sub_questions(
        snapshot,
        max_count=ai.ycs.nodes.ask.adaptive.main.params.MAX_SUB_QUESTIONS,
        max_chars=ai.ycs.nodes.ask.adaptive.main.params.MAX_SUB_QUESTION_CHARS,
    )
    mode = saved_turn.get("mode")
    payload = schemas.RAGSearchRequest(
        question=saved_turn["question"],
        thread_id=saved_turn["thread_id"],
        force_mode=mode if mode in {"fast", "standard", "deep"} else None,
        channel_ids=(
            snapshot.get("channel_ids") if isinstance(snapshot, dict) else None
        ),
        sub_questions=sub_questions,
    )
    return await search_stream(payload, request, resume_turn_id=turn_id)
