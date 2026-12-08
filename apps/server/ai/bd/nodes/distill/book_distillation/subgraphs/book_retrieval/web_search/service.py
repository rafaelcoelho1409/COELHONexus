"""Run bounded, chapter-scoped searches through the configured Search MCP."""

from __future__ import annotations
import ai, domains
from ....... import graphs, skills

import asyncio
import json
import logging
from datetime import datetime, UTC
from typing import Any


logger = logging.getLogger(__name__)


async def _chapter_search_target(
    chapter: dict[str, Any],
    storage: Any,
) -> dict[str, Any] | None:
    chapter_id = chapter.get("chapter_id")
    title = chapter.get("title")
    if (
        not isinstance(chapter_id, str)
        or not chapter_id
        or not isinstance(title, str)
        or not title.strip()
    ):
        return None

    objectives: list[str] = []
    chapter_refs = chapter.get("chapter_refs")
    if isinstance(chapter_refs, list):
        for ref in chapter_refs:
            if not isinstance(ref, dict) or not isinstance(
                ref.get("artifact_key"), str
            ):
                continue
            artifact_key = ref["artifact_key"]
            try:
                if not await storage.exists(artifact_key):
                    continue
                artifact = json.loads(await storage.read_text(artifact_key))
                synthesis = (
                    domains.bd.distill.ai.schemas.ChapterSynthesis.model_validate(
                        artifact.get("synthesis", {}),
                    )
                )
            except Exception:  # noqa: BLE001 — missing chapter metadata must not disable optional search.
                continue
            objectives.extend(
                item.outcome.strip()
                for item in synthesis.learning_objectives
                if item.outcome.strip()
            )
            if len(objectives) >= 3:
                break

    section_path = chapter.get("section_path")
    path = (
        " / ".join(
            str(part).strip()
            for part in section_path
            if isinstance(part, str) and part.strip()
        )
        if isinstance(section_path, list)
        else ""
    )
    path = path[:80]
    objective_context = "; ".join(dict.fromkeys(objectives[:3]))[:250]
    return {
        "chapter_id": chapter_id,
        "title": title.strip(),
        "section_path": path,
        "learning_objectives": [objective_context] if objective_context else [],
    }


async def _invoke_search_agent(
    request: dict[str, Any],
    dependencies: graphs.distill.book_distillation.entities.DistillDependencies,
    session: ai.bd.tools.web_search.entities.SearchSession,
) -> Any:
    with domains.settings.llm_counter.service.llm_context(
        ns="bd",
        run_id=dependencies.run_id,
        node_id="web_search",
        stage="retrieval",
    ):
        return await dependencies.web_search_retriever.ainvoke(
            {
                "messages": [
                    {
                        "role": "user",
                        "content": json.dumps(request, ensure_ascii=False),
                    }
                ],
                "files": skills.service.files_for("distill_web_search_retriever"),
            },
            config={
                "callbacks": [
                    domains.settings.llm_counter.service.LLMCounterCallback()
                ],
            },
            context=session,
        )


def _filter_only_request(
    request: dict[str, Any],
    session: ai.bd.tools.web_search.entities.SearchSession,
) -> dict[str, Any]:
    """Prepare bounded search metadata for the agent's failure-only selection pass."""
    return {
        **request,
        "mode": "filter_only",
        "candidate_sources": [
            {
                key: str(source.get(key) or "")[:limit]
                for key, limit in (
                    ("source_id", 64),
                    ("title", 240),
                    ("url", 500),
                    ("snippet", 1200),
                    ("publisher", 160),
                    ("published_at", 80),
                )
            }
            for source in session.sources.values()
        ],
    }


def _apply_search_result_selection(
    session: ai.bd.tools.web_search.entities.SearchSession,
    result: Any,
) -> dict[str, Any]:
    """Fail closed unless structured decisions cover every candidate exactly once."""
    candidates = list(session.sources.values())
    candidate_ids = {source.get("source_id") for source in candidates}
    if not candidates:
        return {
            "candidate_source_count": 0,
            "filtered_source_count": 0,
            "filter_status": "not_needed",
            "filter_rejections": [],
        }

    structured = result.get("structured_response") if isinstance(result, dict) else None
    try:
        selection = (
            domains.bd.distill.ai.schemas.SearchResultSelectionOutput.model_validate(
                structured
            )
        )
    except Exception:  # noqa: BLE001 — an unreviewed result cannot be sent downstream.
        selection = None

    decisions = selection.decisions if selection is not None else []
    decision_ids = [decision.source_id for decision in decisions]
    if (
        selection is None
        or len(decision_ids) != len(candidates)
        or set(decision_ids) != candidate_ids
    ):
        session.sources.clear()
        session.query_results.clear()
        session.status = "unavailable"
        session.error_type = "SearchResultSelectionUnavailable"
        return {
            "candidate_source_count": len(candidates),
            "filtered_source_count": 0,
            "filter_status": "unavailable",
            "filter_rejections": [],
        }

    decision_by_id = {decision.source_id: decision for decision in decisions}
    selected_ids = {
        source_id for source_id, decision in decision_by_id.items() if decision.keep
    }
    rejected = [
        {
            "source_id": source_id,
            "title": str(session.sources[source_id].get("title") or "Search result")[
                :240
            ],
            "reason": decision.reason,
        }
        for source_id, decision in decision_by_id.items()
        if not decision.keep
    ]
    session.sources = {
        source_id: source
        for source_id, source in session.sources.items()
        if source_id in selected_ids
    }
    session.query_results = {
        query: [source for source in sources if source.get("source_id") in selected_ids]
        for query, sources in session.query_results.items()
    }
    session.status = "complete" if selected_ids else "no_results"
    return {
        "candidate_source_count": len(candidates),
        "filtered_source_count": len(rejected),
        "filter_status": "complete",
        "filter_rejections": rejected,
    }


async def _search_chapter(
    target: dict[str, Any],
    dependencies: graphs.distill.book_distillation.entities.DistillDependencies,
    index: int,
    total: int,
    retry_attempt: int = 0,
) -> dict[str, Any]:
    chapter_id = target["chapter_id"]
    progress = dependencies.progress_callback
    async with dependencies.controls.web_search_semaphore:
        await graphs.service.report_node_item_progress(
            progress,
            "web_search",
            chapter_id,
            "running",
            total_count=total,
        )
        await graphs.service.report_node_activity(
            progress,
            "web_search",
            f"Searching chapter {index} of {total}: {target['title']}",
        )
        session = ai.bd.tools.web_search.entities.SearchSession(
            run_id=(
                f"{dependencies.run_id}-{chapter_id}"
                if retry_attempt == 0
                else f"{dependencies.run_id}-{chapter_id}-retry-{retry_attempt}"
            ),
            max_queries=1,
            max_sources=domains.bd.distill.ai.params.WEB_SEARCH_SOURCES_PER_CHAPTER,
        )
        search_request = {
            "book_title": target.get("book_title", ""),
            "chapter_title": target["title"],
            "section_path": target["section_path"],
            "learning_objectives": target["learning_objectives"],
            "current_date": datetime.now(UTC).date().isoformat(),
        }
        agent_result = None
        try:
            agent_result = await _invoke_search_agent(
                search_request, dependencies, session
            )
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 — external research is optional to the book report.
            logger.warning(
                "BD Distill chapter web search failed chapter_id=%s error_type=%s",
                chapter_id,
                type(error).__name__,
            )
            if not session.queries:
                session.error_type = type(error).__name__

        # Keep the DeepAgent as the query planner, but don't silently omit chapter
        # coverage when its model call fails before invoking the Search MCP tool.
        if not session.queries:
            try:
                await ai.bd.tools.web_search.service.search_mcp_web(
                    session,
                    _fallback_query(target),
                    chapter_id=chapter_id,
                )
            except asyncio.CancelledError:
                raise
            except Exception as error:  # noqa: BLE001 — fallback research remains optional.
                logger.warning(
                    "BD Distill fallback chapter search failed chapter_id=%s error_type=%s",
                    chapter_id,
                    type(error).__name__,
                )
                session.status = "unavailable"
                session.error_type = type(error).__name__
        if not session.queries:
            session.status = "unavailable"
            session.error_type = session.error_type or "SearchQueryNotGenerated"
        if session.sources and not (
            isinstance(agent_result, dict)
            and agent_result.get("structured_response") is not None
        ):
            try:
                agent_result = await _invoke_search_agent(
                    _filter_only_request(search_request, session),
                    dependencies,
                    session,
                )
            except asyncio.CancelledError:
                raise
            except Exception as error:  # noqa: BLE001 — unreviewed search leads are withheld.
                logger.warning(
                    "BD Distill chapter source selection failed chapter_id=%s error_type=%s",
                    chapter_id,
                    type(error).__name__,
                )
        selection_summary = _apply_search_result_selection(session, agent_result)
        if selection_summary["filter_status"] == "unavailable":
            session.status = "unavailable"
        status = session.status
        for source in session.sources.values():
            source["chapter_ids"] = list(
                dict.fromkeys(
                    [
                        *source.get("chapter_ids", []),
                        chapter_id,
                    ]
                )
            )

    await graphs.service.report_node_item_progress(
        progress,
        "web_search",
        chapter_id,
        "done" if status in {"complete", "no_results"} else "failed",
        total_count=total,
    )
    return {
        "chapter_id": chapter_id,
        "title": target["title"],
        "query": session.queries[0] if session.queries else "",
        "status": status,
        "sources": list(session.sources.values()),
        "session": session,
        "query_limit_reached": session.query_limit_reached,
        "retry_attempts": retry_attempt,
        **selection_summary,
    }


def _fallback_query(target: dict[str, Any]) -> str:
    """Build one focused fallback query without spending another LLM call."""
    parts = [target["title"]]
    book_title = target.get("book_title")
    if isinstance(book_title, str) and book_title.strip():
        parts.append(book_title.strip())
    objectives = target.get("learning_objectives")
    if isinstance(objectives, list):
        parts.extend(
            objective.strip()
            for objective in objectives[:2]
            if isinstance(objective, str) and objective.strip()
        )
    parts.extend(("recent research evidence", str(datetime.now(UTC).year)))
    return " ".join(dict.fromkeys(parts))[:400]


async def retrieve(
    state: graphs.distill.book_distillation.states.DistillRunState,
    dependencies: graphs.distill.book_distillation.entities.DistillDependencies,
) -> dict[str, Any]:
    """Search each logical chapter with one bounded query and retain chapter provenance."""
    result_key = domains.bd.distill.ai.params.RETRIEVAL_RESULT_KEY_BY_SOURCE[
        "web_search"
    ]
    if not state.get("include_web"):
        return {
            result_key: {
                "status": "disabled",
                "source": "web_search",
                "evidence": [],
                "queries": [],
                "chapter_queries": [],
            }
        }

    chapter_state = state.get("report_chapters", [])
    chapters = chapter_state if isinstance(chapter_state, list) else []
    targets = []
    for chapter in chapters:
        if isinstance(chapter, dict):
            target = await _chapter_search_target(chapter, dependencies.storage)
            if target is not None:
                book_title = state.get("title")
                target["book_title"] = book_title if isinstance(book_title, str) else ""
                targets.append(target)
    selected = targets
    dependencies.research_search_session.max_queries = max(
        dependencies.research_search_session.max_queries,
        len(selected),
    )
    dependencies.research_search_session.max_sources = max(
        dependencies.research_search_session.max_sources,
        len(selected) * domains.bd.distill.ai.params.WEB_SEARCH_SOURCES_PER_CHAPTER,
    )
    progress = dependencies.progress_callback
    await graphs.service.report_node_work_plan(progress, "web_search", len(selected))
    if not selected:
        return {
            result_key: {
                "status": "no_results",
                "source": "web_search",
                "evidence": [],
                "queries": [],
                "chapter_queries": [],
                "chapters_considered": len(targets),
                "chapters_searched": 0,
                "chapters_with_sources": 0,
                "chapters_skipped_by_budget": 0,
            }
        }

    results = await asyncio.gather(
        *(
            _search_chapter(target, dependencies, index, len(selected))
            for index, target in enumerate(selected, start=1)
        )
    )
    results_by_chapter_id = {result["chapter_id"]: result for result in results}
    chapter_positions = {
        target["chapter_id"]: index for index, target in enumerate(selected, start=1)
    }
    retry_targets = [
        target
        for target in selected
        if results_by_chapter_id[target["chapter_id"]]["status"] == "query_limit"
        and not results_by_chapter_id[target["chapter_id"]]["sources"]
    ]
    for retry_attempt in range(
        1, domains.bd.distill.ai.params.WEB_SEARCH_CHAPTER_RETRY_ATTEMPTS + 1
    ):
        if not retry_targets:
            break
        await asyncio.sleep(
            domains.bd.distill.ai.params.WEB_SEARCH_CHAPTER_RETRY_WAIT_S
        )
        retry_results = await asyncio.gather(
            *(
                _search_chapter(
                    target,
                    dependencies,
                    chapter_positions[target["chapter_id"]],
                    len(selected),
                    retry_attempt=retry_attempt,
                )
                for target in retry_targets
            )
        )
        for result in retry_results:
            results_by_chapter_id[result["chapter_id"]] = result
        retry_targets = [
            target
            for target in retry_targets
            if results_by_chapter_id[target["chapter_id"]]["status"] == "query_limit"
            and not results_by_chapter_id[target["chapter_id"]]["sources"]
        ]
    results = [results_by_chapter_id[target["chapter_id"]] for target in selected]
    chapter_queries = [
        {
            "chapter_id": result["chapter_id"],
            "title": result["title"],
            "query": result["query"],
            "status": result["status"],
            "source_ids": [source["source_id"] for source in result["sources"]],
            "error_type": result["session"].error_type,
            "query_limit_reached": result["query_limit_reached"],
            "retry_attempts": result["retry_attempts"],
            "candidate_source_count": result["candidate_source_count"],
            "filtered_source_count": result["filtered_source_count"],
            "filter_status": result["filter_status"],
            "filter_rejections": result["filter_rejections"],
        }
        for result in results
    ]

    sources_by_id: dict[str, dict[str, Any]] = {}
    for source in (item for result in results for item in result["sources"]):
        source_id = source.get("source_id")
        if not isinstance(source_id, str):
            continue
        prior = sources_by_id.get(source_id)
        if prior is None:
            sources_by_id[source_id] = dict(source)
        else:
            prior["chapter_ids"] = list(
                dict.fromkeys(
                    [
                        *prior.get("chapter_ids", []),
                        *source.get("chapter_ids", []),
                    ]
                )
            )

    # Preserve the bounded top results for every chapter instead of reducing the
    # entire run to one source per chapter when Search MCP returns several results.
    ranked_sources: list[dict[str, Any]] = []
    for result in results:
        for source in result["sources"][
            : domains.bd.distill.ai.params.WEB_SEARCH_SOURCES_PER_CHAPTER
        ]:
            source_id = source.get("source_id")
            if isinstance(source_id, str) and source_id in sources_by_id:
                ranked_sources.append(sources_by_id.pop(source_id))

    ranked_source_ids = {item["source_id"] for item in ranked_sources}
    for chapter_query in chapter_queries:
        chapter_query["source_ids"] = [
            source_id
            for source_id in chapter_query["source_ids"]
            if source_id in ranked_source_ids
        ]

    session = dependencies.research_search_session
    for result in results:
        chapter_session = result["session"]
        session.queries.extend(chapter_session.queries)
        for source in chapter_session.sources.values():
            source_id = source["source_id"]
            if source_id not in ranked_source_ids:
                continue
            prior = session.sources.get(source_id)
            if prior is None:
                session.sources[source_id] = dict(source)
            else:
                prior["chapter_ids"] = list(
                    dict.fromkeys(
                        [
                            *prior.get("chapter_ids", []),
                            *source.get("chapter_ids", []),
                        ]
                    )
                )
    session.provider_id = next(
        (item.get("provider_id") for item in ranked_sources if item.get("provider_id")),
        session.provider_id,
    )
    completed_chapters = sum(
        result["status"] in {"complete", "no_results"} for result in results
    )
    failed_chapters = completed_chapters < len(results)
    session.status = (
        "unavailable"
        if ranked_sources and failed_chapters
        else "complete"
        if ranked_sources
        else _result_status(results)
    )
    session.error_type = next(
        (
            result["session"].error_type
            for result in results
            if result["session"].error_type
        ),
        None,
    )
    evidence = ai.bd.tools.web_search.domain.to_retrieval_evidence(ranked_sources)
    return {
        result_key: {
            "status": session.status,
            "source": "web_search",
            "evidence": evidence,
            "queries": session.queries,
            "chapter_queries": chapter_queries,
            "chapters_considered": len(targets),
            "chapters_searched": sum(
                result["status"] in {"complete", "no_results"} for result in results
            ),
            "chapters_with_sources": sum(
                bool(item["source_ids"]) for item in chapter_queries
            ),
            "candidate_source_count": sum(
                item["candidate_source_count"] for item in chapter_queries
            ),
            "filtered_source_count": sum(
                item["filtered_source_count"] for item in chapter_queries
            ),
            "query_limit_reached_chapters": sum(
                bool(item["query_limit_reached"]) for item in chapter_queries
            ),
            "chapters_skipped_by_budget": max(0, len(targets) - len(selected)),
            "error_type": session.error_type,
        }
    }


def _result_status(results: list[dict[str, Any]]) -> str:
    statuses = [str(result["status"]) for result in results]
    if statuses and all(status == "no_results" for status in statuses):
        return "no_results"
    if "unsupported_provider" in statuses:
        return "unsupported_provider"
    if any(
        status in statuses for status in ("unavailable", "query_limit", "invalid_query")
    ):
        return "unavailable"
    if "disabled" in statuses:
        return "disabled"
    return "no_results"
