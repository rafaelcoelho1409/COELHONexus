"""HTTP orchestration for book-scoped Ask endpoints and streaming turns."""

from __future__ import annotations
import ai, domains, infra
from . import schemas

import asyncio
import json
import logging
import math
import time
import uuid

from fastapi import HTTPException
from fastapi.responses import StreamingResponse


logger = logging.getLogger(__name__)
_ACTIVE_TASKS: dict[int, asyncio.Task] = {}


def _safe_nonnegative_int(value: object) -> int:
    return max(0, value) if type(value) is int else 0


async def get_threads(book_id: str) -> dict:
    await domains.bd.ask.source.conversation.service.ensure_table()
    items = await domains.bd.ask.source.conversation.service.list_threads(book_id)
    return {"items": items, "total": len(items)}


async def get_history(thread_id: str) -> dict:
    await domains.bd.ask.source.conversation.service.ensure_table()
    items = await domains.bd.ask.source.conversation.service.list_turns(thread_id)
    return {"thread_id": thread_id, "items": items, "total": len(items)}


async def get_usage(thread_id: str) -> dict:
    return await domains.settings.llm_counter.service.read_counters("bd", thread_id)


async def branch_thread(thread_id: str, payload: schemas.BranchRequest) -> dict:
    await domains.bd.ask.source.conversation.service.ensure_table()
    book_id = await domains.bd.ask.source.conversation.service.thread_book_id(thread_id)
    if not book_id:
        raise HTTPException(status_code=404, detail="Ask thread not found")
    new_thread_id = uuid.uuid4().hex[:12]
    copied = await domains.bd.ask.source.conversation.service.branch_thread(
        thread_id,
        new_thread_id,
        book_id,
        payload.up_to_created_at,
    )
    return {"new_thread_id": new_thread_id, "copied": copied}


async def delete_thread(thread_id: str) -> dict:
    await domains.bd.ask.source.conversation.service.ensure_table()
    return {
        "deleted": await domains.bd.ask.source.conversation.service.delete_thread(
            thread_id
        )
    }


async def resume_turn(turn_id: int) -> StreamingResponse:
    await domains.bd.ask.source.conversation.service.ensure_table()
    saved_turn = await domains.bd.ask.source.conversation.service.get_turn_for_resume(
        turn_id
    )
    if saved_turn is None:
        raise HTTPException(status_code=404, detail="Ask turn not found")
    payload = schemas.AskRequest(
        question=saved_turn["question"],
        thread_id=saved_turn["thread_id"],
        book_id=saved_turn["book_id"],
    )
    return await ask_stream(payload, resume_turn_id=turn_id)


async def cancel_turn(turn_id: int) -> dict:
    task = _ACTIVE_TASKS.get(turn_id)
    if task is not None and not task.done():
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    deleted = await domains.bd.ask.source.conversation.service.delete_turn(turn_id)
    return {"cancelled": True, "deleted": deleted}


async def _discard_unstarted_turn(
    turn_id: int,
    active_turn_key: str,
    reason: str,
) -> None:
    try:
        await domains.bd.ask.source.conversation.service.delete_turn(turn_id)
    except Exception:
        logger.exception("[bd:ask] could not remove unstarted turn after %s", reason)
    try:
        async with infra.valkey.service.client() as redis:
            await redis.delete(active_turn_key)
    except Exception:
        logger.exception(
            "[bd:ask] could not clear unstarted turn lease after %s", reason
        )


def _citation_event(state: dict) -> list[dict]:
    citations = state.get("citations") or []
    return citations if isinstance(citations, list) else []


def _thinking_update(thinking: dict, node: str, update: dict) -> None:
    graph = thinking.setdefault(
        "graph",
        {
            "route": "",
            "active_node": None,
            "active_nodes": [],
            "visited_nodes": [],
            "retrieval_sources": [],
            "status": "running",
        },
    )
    subgraph_node = node in {
        "prepare_retrieval",
        "elasticsearch",
        "qdrant",
        "neo4j",
        "web_search",
        "fuse_evidence",
    }
    graph_node = node
    graph["status"] = "running"
    if subgraph_node and node not in graph["visited_nodes"]:
        graph["visited_nodes"].append(node)
    if subgraph_node:
        active_nodes = graph.setdefault("active_nodes", [])
        active_nodes[:] = [
            active
            for active in active_nodes
            if active
            in {
                "prepare_retrieval",
                "elasticsearch",
                "qdrant",
                "neo4j",
                "web_search",
                "fuse_evidence",
            }
        ]
        node_status = update.get("status")
        if node_status == "running":
            if node not in active_nodes:
                active_nodes.append(node)
        elif node_status in {"done", "failed"}:
            active_nodes[:] = [active for active in active_nodes if active != node]
        graph["active_node"] = active_nodes[-1] if active_nodes else None
    else:
        graph["active_node"] = graph_node
        graph["active_nodes"] = [graph_node]
        if graph_node not in graph["visited_nodes"]:
            graph["visited_nodes"].append(graph_node)
    if update.get("intent") == "conversation":
        graph["route"] = "conversation"
    elif update.get("mode") in {"fast", "standard", "deep"}:
        graph["route"] = update["mode"]
    if update.get("external_search_status") is not None:
        thinking["external_search_status"] = update["external_search_status"]
    if update.get("external_search_provider") is not None:
        thinking["external_search_provider"] = update["external_search_provider"]
    if update.get("external_search_error") is not None:
        thinking["external_search_error"] = str(update["external_search_error"])[:100]
    if update.get("retrieval_coverage") is not None:
        thinking["retrieval_coverage"] = update["retrieval_coverage"]
    if update.get("grading_error_type") is not None:
        thinking["grading_error_type"] = str(update["grading_error_type"])[:100]
    if update.get("generation_error_type") is not None:
        thinking["generation_error_type"] = str(update["generation_error_type"])[
            :100
        ]
    if update.get("planning_error_type") is not None:
        thinking["planning_error_type"] = str(update["planning_error_type"])[:100]
    if isinstance(update.get("grading_diagnostics"), dict):
        thinking["grading_diagnostics"] = update["grading_diagnostics"]
    if update.get("generation_recovery_attempted") is not None:
        thinking["generation_recovery_attempted"] = bool(
            update["generation_recovery_attempted"]
        )
    if update.get("verification_status") is not None:
        thinking["verification_status"] = update["verification_status"]
    if update.get("verification_error_type") is not None:
        thinking["verification_error_type"] = str(update["verification_error_type"])[
            :100
        ]
    if update.get("verification_reasoning") is not None:
        thinking["verification_reasoning"] = str(update["verification_reasoning"])[:500]
    if isinstance(update.get("verification_diagnostics"), dict):
        thinking["verification_diagnostics"] = update["verification_diagnostics"]
    if update.get("document_count") is not None:
        thinking["evidence_count"] = int(update["document_count"])
    if update.get("retrieval_sources") is not None:
        graph["retrieval_sources"] = list(update.get("retrieval_sources") or [])
    diagnostics = update.get("retrieval_diagnostics")
    if isinstance(diagnostics, dict):
        sources_by_query = diagnostics.get("sources_by_query")
        safe_sources_by_query = {}
        if isinstance(sources_by_query, dict):
            for query, source_results in list(sources_by_query.items())[:6]:
                if not isinstance(query, str) or not isinstance(source_results, dict):
                    continue
                safe_source_results = {}
                for source in ("elasticsearch", "qdrant", "neo4j", "web_search"):
                    result = source_results.get(source)
                    if not isinstance(result, dict):
                        continue
                    evidence_count = result.get("evidence_count")
                    duration_ms = result.get("duration_ms")
                    safe_source_results[source] = {
                        "status": str(result.get("status") or "unavailable")[:40],
                        "evidence_count": (
                            max(0, evidence_count) if type(evidence_count) is int else 0
                        ),
                        "error_type": str(result.get("error_type") or "")[:100],
                        "duration_ms": (
                            max(0, duration_ms) if type(duration_ms) is int else 0
                        ),
                    }
                safe_sources_by_query[query[:400]] = safe_source_results
        fusion = diagnostics.get("fusion")
        safe_fusion = None
        if isinstance(fusion, dict):
            weights = fusion.get("source_weights")
            safe_weights = {}
            if isinstance(weights, dict):
                for source in ("elasticsearch", "qdrant", "neo4j"):
                    value = weights.get(source)
                    if isinstance(value, (int, float)) and math.isfinite(value):
                        safe_weights[source] = float(value)
            reranker = fusion.get("reranker")
            safe_reranker = {}
            if isinstance(reranker, dict):
                safe_reranker = {
                    "status": str(reranker.get("status") or "unknown")[:40],
                    "candidate_count": _safe_nonnegative_int(
                        reranker.get("candidate_count")
                    ),
                    "duration_ms": _safe_nonnegative_int(reranker.get("duration_ms")),
                    "error_type": str(reranker.get("error_type") or "")[:100],
                }
            safe_fusion = {
                "algorithm": str(fusion.get("algorithm") or "")[:80],
                "rrf_k": _safe_nonnegative_int(fusion.get("rrf_k")),
                "source_weights": safe_weights,
                "query_fusion_count": _safe_nonnegative_int(
                    fusion.get("query_fusion_count")
                ),
                "source_candidate_count": _safe_nonnegative_int(
                    fusion.get("source_candidate_count")
                ),
                "book_candidate_count": _safe_nonnegative_int(
                    fusion.get("book_candidate_count")
                ),
                "web_candidate_count": _safe_nonnegative_int(
                    fusion.get("web_candidate_count")
                ),
                "reranker": safe_reranker,
                "selected_count": _safe_nonnegative_int(fusion.get("selected_count")),
                "selected_book_count": _safe_nonnegative_int(
                    fusion.get("selected_book_count")
                ),
                "selected_web_count": _safe_nonnegative_int(
                    fusion.get("selected_web_count")
                ),
            }
        thinking["retrieval_diagnostics"] = {
            "queries": [
                str(query)[:400]
                for query in diagnostics.get("queries", [])[:6]
                if isinstance(query, str)
            ]
            if isinstance(diagnostics.get("queries"), list)
            else [],
            "sources_by_query": safe_sources_by_query,
            "fusion": safe_fusion,
        }
    node_stage = {
        "plan_research": ("plan", "Planning book research"),
        "retrieve_evidence": ("retrieve", "Searching book passages and evidence graph"),
        "prepare_retrieval": ("retrieve", "Preparing book searches"),
        "elasticsearch": ("retrieve", "Searching Elasticsearch"),
        "qdrant": ("retrieve", "Searching Qdrant"),
        "neo4j": ("retrieve", "Searching Neo4j"),
        "web_search": ("retrieve", "Searching the configured external source"),
        "fuse_evidence": ("retrieve", "Combining book evidence"),
        "search_external": ("retrieve", "Searching the configured external source"),
        "rewrite_query": ("retrieve", "Refining the book search"),
        "direct_answer": ("generate", "Replying to the conversation"),
        "grade_documents": ("grade", "Checking evidence relevance"),
        "generate": ("generate", "Writing from book evidence"),
        "synthesize": ("generate", "Synthesizing chapter findings"),
        "critic": ("verify", "Verifying answer support"),
        "format_citations": ("verify", "Linking answer citations"),
    }
    order = ["plan", "retrieve", "grade", "generate", "verify"]
    if node in node_stage:
        stage, action = node_stage[node]
        index = order.index(stage)
        for position, name in enumerate(order):
            value = thinking["stages"].setdefault(
                name, {"status": "queued", "action": ""}
            )
            if position < index:
                value.update(status="done", action="")
            elif position == index:
                value.update(status="active", action=action)
    if update.get("mode"):
        thinking["mode"] = update["mode"]
    if update.get("sub_questions"):
        thinking["deep"] = {
            "research_plan": update.get("research_plan", ""),
            "sub_questions": [
                {
                    "question": question,
                    "status": "queued",
                    "answer": "",
                    "answer_preview": "",
                    "supported": None,
                    "evidence_preview": "",
                    "retrieval_sources": [],
                }
                for question in update["sub_questions"]
            ],
            "confidence_score": None,
        }
    if update.get("research_plan") and isinstance(thinking.get("deep"), dict):
        thinking["deep"]["research_plan"] = update["research_plan"]
    if update.get("sub_results") and isinstance(thinking.get("deep"), dict):
        results = {
            item.get("sub_question"): item
            for item in update["sub_results"]
            if isinstance(item, dict)
        }
        for item in thinking["deep"].get("sub_questions", []):
            result = results.get(item["question"])
            if result is not None:
                item.update(
                    status="done",
                    evidence_preview=result.get("evidence_preview") or "",
                    retrieval_sources=result.get("retrieval_sources") or [],
                )
                if result.get("answer"):
                    item["answer"] = result["answer"]
                    item["answer_preview"] = result["answer"][:200]
    if update.get("sub_answers") and isinstance(thinking.get("deep"), dict):
        answers = {
            item.get("sub_question"): item
            for item in update["sub_answers"]
            if isinstance(item, dict)
        }
        for item in thinking["deep"].get("sub_questions", []):
            result = answers.get(item["question"])
            if result is not None:
                answer = result.get("answer", "")
                if answer:
                    item["answer"] = answer
                    item["answer_preview"] = answer[:200]
                if isinstance(result.get("supported"), bool):
                    item["supported"] = result["supported"]
                if result.get("evidence_preview"):
                    item["evidence_preview"] = result["evidence_preview"]
                if result.get("retrieval_sources"):
                    item["retrieval_sources"] = result["retrieval_sources"]
    if update.get("confidence_score") is not None and isinstance(
        thinking.get("deep"), dict
    ):
        thinking["deep"]["confidence_score"] = update["confidence_score"]
    if update.get("citations"):
        thinking["citations"] = update["citations"]
    if update.get("retrieval_coverage") is not None:
        thinking["retrieval_coverage"] = update["retrieval_coverage"]
    thinking["_seq"] = int(thinking.get("_seq", 0)) + 1


def _event(
    node: str,
    update: dict,
    turn_id: int,
    elapsed_ms: int | None = None,
    graph: dict | None = None,
) -> dict:
    event = {"node": node, "turn_id": turn_id}
    if graph is not None:
        event["graph"] = graph
    for key in (
        "mode",
        "intent",
        "confidence_score",
        "citations",
        "sub_questions",
        "research_plan",
        "sub_results",
        "sub_answers",
        "latest_sub_question",
        "latest_sub_answer",
        "latest_sub_answer_preview",
        "retrieval_sources",
        "retrieval_diagnostics",
        "verification_status",
        "verification_error_type",
        "verification_reasoning",
        "verification_diagnostics",
        "grading_error_type",
        "generation_error_type",
        "grading_diagnostics",
        "generation_recovery_attempted",
        "retrieval_coverage",
        "planning_error_type",
        "external_search_status",
        "external_search_provider",
        "external_search_error",
    ):
        if key in update:
            event[key] = update[key]
    if node in {"direct_answer", "format_citations"} and "generation" in update:
        # Do not render draft claims before they pass the evidence critic.
        event["generation"] = update["generation"]
    if "documents" in update or "document_count" in update:
        event["documents"] = True
        event["document_count"] = update.get("document_count", 0)
    if elapsed_ms is not None:
        event["duration_ms"] = elapsed_ms
    return event


async def ask_stream(
    payload: schemas.AskRequest,
    *,
    resume_turn_id: int | None = None,
) -> StreamingResponse:
    await domains.bd.ask.source.conversation.service.ensure_table()
    saved_turn = None
    if resume_turn_id is not None:
        saved_turn = (
            await domains.bd.ask.source.conversation.service.get_turn_for_resume(
                resume_turn_id
            )
        )
        if saved_turn is None:
            raise HTTPException(status_code=404, detail="Ask turn not found")
        if (
            saved_turn["thread_id"] != payload.thread_id
            or saved_turn["book_id"] != payload.book_id
        ):
            raise HTTPException(status_code=409, detail="Ask turn scope does not match")
    prior_book = await domains.bd.ask.source.conversation.service.thread_book_id(
        payload.thread_id
    )
    if prior_book is not None and prior_book != payload.book_id:
        raise HTTPException(
            status_code=409, detail="An Ask thread is locked to its original book"
        )
    index = (
        await domains.bd.ingestion.ai.retrieval_index.runs.service.read_current_index(
            payload.book_id
        )
    )
    if index is None:
        raise HTTPException(
            status_code=409,
            detail="This book has no completed Ingestion retrieval index to ask about",
        )
    # app.state.llm is built once during server startup. Settings can change
    # after that, so build a per-turn model using the current chat endpoint.
    try:
        model = domains.settings.chat.service.build_chat_model(timeout_s=600.0)
    except Exception as error:
        logger.exception("[bd:ask] configured chat model is unavailable")
        raise HTTPException(
            status_code=503,
            detail="The configured chat endpoint is unavailable",
        ) from error
    history = (
        []
        if resume_turn_id is not None
        else await domains.bd.ask.source.conversation.service.history(payload.thread_id)
    )
    turn_id = resume_turn_id
    active_turn_key = ""
    try:
        async with (
            infra.valkey.service.client() as redis,
            redis.lock(
                domains.bd.ingestion.ai.progress.keys.book_mutation_lock_key(
                    payload.book_id
                ),
                timeout=120,
                blocking_timeout=30,
            ),
        ):
            prior_book = (
                await domains.bd.ask.source.conversation.service.thread_book_id(
                    payload.thread_id
                )
            )
            if prior_book is not None and prior_book != payload.book_id:
                raise HTTPException(
                    status_code=409,
                    detail="An Ask thread is locked to its original book",
                )
            index = await domains.bd.ingestion.ai.retrieval_index.runs.service.read_current_index(
                payload.book_id
            )
            if index is None:
                raise HTTPException(
                    status_code=409,
                    detail="This book has no completed Ingestion retrieval index to ask about",
                )
            indexed_run_id = index["agentic_run_id"]
            lease_acquired = False
            try:
                if resume_turn_id is None:
                    turn_id = (
                        await domains.bd.ask.source.conversation.service.insert_turn(
                            payload.book_id,
                            indexed_run_id,
                            payload.thread_id,
                            payload.question,
                        )
                    )
                active_turn_key = (
                    domains.bd.ask.source.conversation.keys.active_turn_key(
                        payload.book_id, f"turn-{turn_id}"
                    )
                )
                lease_acquired = bool(
                    await redis.set(
                        active_turn_key,
                        "1",
                        ex=domains.bd.ask.source.conversation.params.ACTIVE_TURN_TTL_S,
                        nx=True,
                    )
                )
                if not lease_acquired:
                    raise HTTPException(
                        status_code=409,
                        detail="This Ask turn is already running",
                    )
            except Exception:
                if lease_acquired:
                    await redis.delete(active_turn_key)
                if resume_turn_id is None and turn_id is not None:
                    await domains.bd.ask.source.conversation.service.delete_turn(
                        turn_id
                    )
                raise
    except HTTPException:
        raise
    except Exception as error:
        logger.exception("[bd:ask] could not reserve or create conversation turn")
        raise HTTPException(
            status_code=503, detail="Ask conversation storage is unavailable"
        ) from error
    try:
        run_id = saved_turn["run_id"] if saved_turn is not None else indexed_run_id
        runtime = domains.bd.ask.ai.service.build_runtime(
            payload.book_id,
            run_id,
            counter_run_id=payload.thread_id,
            model=model,
            checkpointer=infra.postgres.service.get_checkpointer(),
        )
    except Exception as error:
        logger.exception("[bd:ask] could not construct the adaptive Ask graph")
        if resume_turn_id is None:
            await _discard_unstarted_turn(
                turn_id,
                active_turn_key,
                "graph construction failure",
            )
        else:
            try:
                async with infra.valkey.service.client() as redis:
                    await redis.delete(active_turn_key)
            except Exception:
                logger.exception("[bd:ask] could not release resume lease")
        raise HTTPException(
            status_code=503,
            detail="The BD Ask graph could not be constructed",
        ) from error
    graph = runtime.graph
    context = runtime.context
    initial_state = domains.bd.ask.ai.service.initial_state(
        question=payload.question,
        thread_id=payload.thread_id,
        turn_id=str(turn_id),
        conversation_history=history,
        force_mode=payload.force_mode,
        sub_questions=payload.sub_questions,
    )
    config = {
        "configurable": {
            "thread_id": domains.bd.ask.source.conversation.keys.checkpoint_thread_id(
                turn_id
            ),
        },
        "recursion_limit": ai.bd.graphs.ask.adaptive.params.RECURSION_LIMIT,
    }
    if resume_turn_id is not None:
        try:
            snapshot = await graph.aget_state(config)
        except Exception:
            try:
                async with infra.valkey.service.client() as redis:
                    await redis.delete(active_turn_key)
            except Exception:
                logger.exception("[bd:ask] could not release resume lease")
            raise
        if not snapshot.next:
            try:
                async with infra.valkey.service.client() as redis:
                    await redis.delete(active_turn_key)
            except Exception:
                logger.exception("[bd:ask] could not release resume lease")
            raise HTTPException(
                status_code=409,
                detail="This Ask turn has no pending checkpoint to resume",
            )
        initial_state = dict(snapshot.values or {})
    run_id = payload.thread_id
    domains.settings.llm_counter.service.set_context(ns="bd", run_id=run_id)
    started = time.monotonic()
    thinking = dict((saved_turn or {}).get("thinking_state") or {})
    if not thinking:
        thinking = {
            "stages": {
                "plan": {"status": "active", "action": "Planning book research"},
                "retrieve": {"status": "queued", "action": ""},
                "grade": {"status": "queued", "action": ""},
                "generate": {"status": "queued", "action": ""},
                "verify": {"status": "queued", "action": ""},
            },
            "book_id": payload.book_id,
            "citations": [],
            "deep": None,
            "graph": {
                "route": "",
                "active_node": "plan_research",
                "active_nodes": ["plan_research"],
                "visited_nodes": [],
                "retrieval_sources": [],
                "status": "running",
            },
            "_seq": 0,
        }
    if saved_turn is not None:
        thinking.setdefault("graph", {}).update(status="running")
    try:
        await domains.bd.ask.source.conversation.service.update_snapshot(
            turn_id,
            saved_turn["mode"] if saved_turn is not None else "",
            thinking,
        )
    except Exception as error:
        logger.exception("[bd:ask] could not initialize conversation turn state")
        if resume_turn_id is None:
            await _discard_unstarted_turn(
                turn_id,
                active_turn_key,
                "initial state failure",
            )
        else:
            try:
                async with infra.valkey.service.client() as redis:
                    await redis.delete(active_turn_key)
            except Exception:
                logger.exception("[bd:ask] could not release resume lease")
        raise HTTPException(
            status_code=503,
            detail="Ask could not initialize the saved run state",
        ) from error
    queue: asyncio.Queue = asyncio.Queue()
    snapshot_lock = asyncio.Lock()

    @infra.langfuse.features.bd.trace_run(
        "ask",
        book_id=payload.book_id,
        run_id=str(turn_id),
        session_id=payload.thread_id,
        metadata={"mode": payload.force_mode or "auto", "channel": "http"},
        input_data={"question_chars": len(payload.question)},
    )
    async def _produce() -> dict:
        final_state: dict = dict(initial_state or {})
        run_summary: dict = {"status": "running"}

        async def _heartbeat() -> None:
            while True:
                await asyncio.sleep(
                    ai.bd.graphs.ask.adaptive.params.HEARTBEAT_INTERVAL_S
                )
                try:
                    async with infra.valkey.service.client() as redis:
                        await redis.expire(
                            active_turn_key,
                            domains.bd.ask.source.conversation.params.ACTIVE_TURN_TTL_S,
                        )
                except Exception:
                    logger.exception("[bd:ask] could not renew active-turn lease")
                thinking["_seq"] = int(thinking.get("_seq", 0)) + 1
                thinking["duration_ms"] = int((time.monotonic() - started) * 1000)
                async with snapshot_lock:
                    await domains.bd.ask.source.conversation.service.update_snapshot(
                        turn_id,
                        thinking.get("mode", ""),
                        thinking,
                    )
                await queue.put(("heartbeat", None))

        heartbeat_task = asyncio.create_task(
            _heartbeat(), name=f"bd-ask-heartbeat-{turn_id}"
        )
        try:
            async for streamed in domains.settings.observability.service.langfuse_astream(
                graph,
                None if resume_turn_id is not None else initial_state,
                config,
                app="bd",
                feature="ask",
                context=context,
                stream_mode=["updates", "custom"],
            ):
                if isinstance(streamed, tuple) and len(streamed) == 2:
                    stream_kind, values = streamed
                    if stream_kind == "custom":
                        if isinstance(values, dict):
                            custom_node = str(values.get("node") or "retrieve_evidence")
                            _thinking_update(thinking, custom_node, values)
                            thinking["duration_ms"] = int(
                                (time.monotonic() - started) * 1000
                            )
                            async with snapshot_lock:
                                await domains.bd.ask.source.conversation.service.update_snapshot(
                                    turn_id,
                                    thinking.get("mode", ""),
                                    thinking,
                                )
                            await queue.put(
                                (
                                    "event",
                                    {
                                        **values,
                                        "turn_id": turn_id,
                                        "graph": thinking.get("graph"),
                                    },
                                )
                            )
                        continue
                else:
                    values = streamed
                if not isinstance(values, dict):
                    continue
                for node, update in values.items():
                    if not isinstance(update, dict):
                        continue
                    final_state.update(update)
                    _thinking_update(thinking, node, update)
                    thinking["duration_ms"] = int((time.monotonic() - started) * 1000)
                    async with snapshot_lock:
                        await (
                            domains.bd.ask.source.conversation.service.update_snapshot(
                                turn_id,
                                final_state.get("mode", ""),
                                thinking,
                            )
                        )
                    await queue.put(
                        (
                            "event",
                            _event(node, update, turn_id, graph=thinking.get("graph")),
                        )
                    )
            answer = str(final_state.get("generation", ""))
            if not answer.strip():
                raise RuntimeError(
                    "BD Ask graph completed without generating an answer"
                )
            failure = next(
                (
                    (stage, error_type)
                    for stage, error_type in (
                        ("grade", final_state.get("grading_error_type")),
                        ("generate", final_state.get("generation_error_type")),
                        ("verify", final_state.get("verification_error_type")),
                    )
                    if error_type
                ),
                None,
            )
            run_status = "failed" if failure else "done"
            run_summary = {
                "status": run_status,
                "confidence_score": final_state.get("confidence_score"),
                "verification_status": final_state.get("verification_status"),
                "citations": final_state.get("citations"),
            }
            stage_order = ("plan", "retrieve", "grade", "generate", "verify")
            failure_stage = failure[0] if failure else None
            failure_index = (
                stage_order.index(failure_stage) if failure_stage in stage_order else -1
            )
            for index, stage_name in enumerate(stage_order):
                stage = thinking["stages"].get(stage_name)
                if not isinstance(stage, dict):
                    continue
                if failure_index < 0 or index < failure_index:
                    stage.update(status="done", action="")
                elif index == failure_index:
                    stage.update(status="failed", action="")
                else:
                    stage.update(status="skipped", action="")
            if failure:
                thinking["failure_stage"] = failure_stage
                thinking["failure_type"] = str(failure[1])[:100]
            thinking["graph"].update(
                active_node=None,
                active_nodes=[],
                status=run_status,
            )
            duration_ms = int((time.monotonic() - started) * 1000)
            thinking["duration_ms"] = duration_ms
            try:
                thinking[
                    "usage"
                ] = await domains.settings.llm_counter.service.read_counters(
                    "bd",
                    run_id,
                )
            except Exception as error:
                logger.warning(
                    "[bd:ask] usage counters unavailable error_type=%s",
                    type(error).__name__,
                )
                thinking["usage"] = {"total": None, "by_node": {}}
            await domains.bd.ask.source.conversation.service.update_turn(
                turn_id,
                answer,
                final_state.get("mode", "standard"),
                thinking,
            )
            try:
                await infra.postgres.service.delete_checkpoint_thread(
                    domains.bd.ask.source.conversation.keys.checkpoint_thread_id(
                        turn_id
                    )
                )
            except Exception:
                logger.exception(
                    "[bd:ask] could not clean completed turn checkpoints turn_id=%s",
                    turn_id,
                )
            await queue.put(
                (
                    "event",
                    {
                        "node": "end",
                        "turn_id": turn_id,
                        "duration_ms": duration_ms,
                        "usage": thinking.get("usage"),
                        "citations": _citation_event(final_state),
                        "failure_stage": failure_stage,
                        "graph": thinking.get("graph"),
                    },
                )
            )
        except asyncio.CancelledError:
            raise
        except Exception as error:
            run_summary = {"status": "failed"}
            logger.exception("[bd:ask] graph execution failed")
            failure = (
                f"Error generating answer: {type(error).__name__}: {str(error)[:240]}"
            )
            for stage in thinking["stages"].values():
                if stage.get("status") == "active":
                    stage.update(status="failed", action="")
            thinking["graph"].update(active_node=None, active_nodes=[], status="failed")
            thinking["duration_ms"] = int((time.monotonic() - started) * 1000)
            try:
                await domains.bd.ask.source.conversation.service.update_turn(
                    turn_id,
                    failure,
                    final_state.get("mode", "standard"),
                    thinking,
                )
            except Exception:
                logger.exception("[bd:ask] failed to persist graph error")
            await queue.put(
                (
                    "event",
                    {
                        "node": "error",
                        "turn_id": turn_id,
                        "error": failure,
                        "graph": thinking.get("graph"),
                    },
                )
            )
            await queue.put(
                (
                    "event",
                    {
                        "node": "end",
                        "turn_id": turn_id,
                        "duration_ms": thinking["duration_ms"],
                        "graph": thinking.get("graph"),
                    },
                )
            )
        finally:
            heartbeat_task.cancel()
            await asyncio.gather(heartbeat_task, return_exceptions=True)
            try:
                async with infra.valkey.service.client() as redis:
                    await redis.delete(active_turn_key)
            except Exception:
                logger.exception("[bd:ask] could not clear active-turn lease")
            _ACTIVE_TASKS.pop(turn_id, None)
            await queue.put(("done", None))
        return run_summary

    task = asyncio.create_task(_produce(), name=f"bd-ask-{turn_id}")
    _ACTIVE_TASKS[turn_id] = task

    async def _stream():
        yield "data: " + json.dumps({"node": "_meta", "turn_id": turn_id}) + "\n\n"
        while True:
            kind, value = await queue.get()
            if kind == "done":
                break
            if kind == "heartbeat":
                yield ": keepalive\n\n"
                continue
            yield "data: " + json.dumps(value, ensure_ascii=False, default=str) + "\n\n"

    return StreamingResponse(
        _stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
    )
