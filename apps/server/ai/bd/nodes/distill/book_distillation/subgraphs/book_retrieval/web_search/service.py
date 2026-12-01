"""Run bounded, chapter-scoped searches through the configured Search MCP."""
from __future__ import annotations
import ai
import domains
from ....... import graphs

import asyncio
import json
import logging
from typing import Any


logger = logging.getLogger(__name__)


async def _chapter_search_target(
    chapter: dict[str, Any],
    storage: Any,
) -> dict[str, str] | None:
    chapter_id = chapter.get("chapter_id")
    title = chapter.get("title")
    if not isinstance(chapter_id, str) or not chapter_id or not isinstance(title, str) or not title.strip():
        return None

    objectives: list[str] = []
    chapter_refs = chapter.get("chapter_refs")
    if isinstance(chapter_refs, list):
        for ref in chapter_refs:
            if not isinstance(ref, dict) or not isinstance(ref.get("artifact_key"), str):
                continue
            artifact_key = ref["artifact_key"]
            try:
                if not await storage.exists(artifact_key):
                    continue
                artifact = json.loads(await storage.read_text(artifact_key))
                synthesis = domains.bd.distill.ai.schemas.ChapterSynthesis.model_validate(
                    artifact.get("synthesis", {}),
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
    path = " / ".join(
        str(part).strip()
        for part in section_path
        if isinstance(part, str) and part.strip()
    ) if isinstance(section_path, list) else ""
    path = path[:80]
    objective_context = "; ".join(dict.fromkeys(objectives[:3]))[:250]
    query_parts = [f'"{title.strip()}"']
    if path and path.casefold() != title.strip().casefold():
        query_parts.append(path)
    if objective_context:
        query_parts.append(objective_context)
    query_suffix = "recent research and developments"
    query_prefix = " ".join(query_parts)
    return {
        "chapter_id": chapter_id,
        "title": title.strip(),
        "query": f"{query_prefix[:400 - len(query_suffix) - 1].rstrip()} {query_suffix}",
    }


def _bounded_chapter_targets(
    targets: list[dict[str, str]],
    limit: int,
) -> list[dict[str, str]]:
    """Spread a fixed search budget across the full book instead of front-loading it."""
    if limit <= 0:
        return []
    if len(targets) <= limit:
        return targets
    if limit <= 1:
        return [targets[0]]
    indexes = [round(index * (len(targets) - 1) / (limit - 1)) for index in range(limit)]
    return [targets[index] for index in indexes]


async def _search_chapter(
    target: dict[str, str],
    dependencies: graphs.distill.book_distillation.entities.DistillDependencies,
    index: int,
    total: int,
) -> dict[str, Any]:
    chapter_id = target["chapter_id"]
    progress = dependencies.progress_callback
    async with dependencies.controls.web_search_semaphore:
        await graphs.service.report_node_item_progress(
            progress,
            "web_search",
            chapter_id,
            "running",
            total_count = total,
        )
        await graphs.service.report_node_activity(
            progress,
            "web_search",
            f"Searching chapter {index} of {total}: {target['title']}",
        )
        session = ai.bd.tools.web_search.entities.SearchSession(
            run_id = f"{dependencies.run_id}-{chapter_id}",
            max_queries = 1,
            max_sources = domains.bd.distill.ai.params.WEB_SEARCH_SOURCES_PER_CHAPTER,
        )
        try:
            result = await ai.bd.tools.web_search.service.search_mcp_web(
                session,
                target["query"],
                chapter_id,
            )
            payload = json.loads(result)
            result_status = payload.get("status") if isinstance(payload, dict) else None
            valid_statuses = {
                "disabled",
                "invalid_query",
                "no_results",
                "complete",
                "query_limit",
                "unavailable",
                "unsupported_provider",
            }
            status = (
                result_status
                if isinstance(result_status, str) and result_status in valid_statuses
                else session.status
            )
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 — external research is optional to the book report.
            logger.warning(
                "BD Distill chapter web search failed chapter_id=%s error_type=%s",
                chapter_id,
                type(error).__name__,
            )
            status = "unavailable"

    await graphs.service.report_node_item_progress(
        progress,
        "web_search",
        chapter_id,
        "done",
        total_count = total,
    )
    return {
        "chapter_id": chapter_id,
        "title": target["title"],
        "query": target["query"],
        "status": status,
        "sources": list(session.sources.values()),
        "session": session,
    }


async def retrieve(
    state: graphs.distill.book_distillation.states.DistillRunState,
    dependencies: graphs.distill.book_distillation.entities.DistillDependencies,
) -> dict[str, Any]:
    """Search each logical chapter with one bounded query and retain chapter provenance."""
    result_key = domains.bd.distill.ai.params.RETRIEVAL_RESULT_KEY_BY_SOURCE["web_search"]
    if not state.get("include_web"):
        return {result_key: {
            "status": "disabled",
            "source": "web_search",
            "evidence": [],
            "queries": [],
            "chapter_queries": [],
        }}

    chapter_state = state.get("report_chapters", [])
    chapters = chapter_state if isinstance(chapter_state, list) else []
    targets = []
    for chapter in chapters:
        if isinstance(chapter, dict):
            target = await _chapter_search_target(chapter, dependencies.storage)
            if target is not None:
                targets.append(target)
    selected = _bounded_chapter_targets(
        targets,
        domains.bd.distill.ai.params.WEB_SEARCH_MAX_CHAPTERS,
    )
    progress = dependencies.progress_callback
    await graphs.service.report_node_work_plan(progress, "web_search", len(selected))
    if not selected:
        return {result_key: {
            "status": "no_results",
            "source": "web_search",
            "evidence": [],
            "queries": [],
            "chapter_queries": [],
            "chapters_considered": len(targets),
            "chapters_searched": 0,
        }}

    results = await asyncio.gather(*(
        _search_chapter(target, dependencies, index, len(selected))
        for index, target in enumerate(selected, start = 1)
    ))
    chapter_queries = [
        {
            "chapter_id": result["chapter_id"],
            "title": result["title"],
            "query": result["query"],
            "status": result["status"],
            "source_ids": [source["source_id"] for source in result["sources"]],
        }
        for result in results
    ]

    sources_by_id: dict[str, dict[str, Any]] = {}
    for source in (
        item
        for result in results
        for item in result["sources"]
    ):
        source_id = source.get("source_id")
        if not isinstance(source_id, str):
            continue
        prior = sources_by_id.get(source_id)
        if prior is None:
            sources_by_id[source_id] = dict(source)
        else:
            prior["chapter_ids"] = list(dict.fromkeys([
                *prior.get("chapter_ids", []),
                *source.get("chapter_ids", []),
            ]))

    ranked_sources: list[dict[str, Any]] = []
    for source_index in range(domains.bd.distill.ai.params.WEB_SEARCH_SOURCES_PER_CHAPTER):
        for result in results:
            if source_index < len(result["sources"]):
                source = result["sources"][source_index]
                source_id = source.get("source_id")
                if isinstance(source_id, str) and source_id in sources_by_id:
                    ranked_sources.append(sources_by_id.pop(source_id))
                if len(ranked_sources) >= domains.bd.distill.ai.params.WEB_SEARCH_MAX_SOURCES:
                    break
        if len(ranked_sources) >= domains.bd.distill.ai.params.WEB_SEARCH_MAX_SOURCES:
            break

    ranked_source_ids = {item["source_id"] for item in ranked_sources}
    for chapter_query in chapter_queries:
        chapter_query["source_ids"] = [
            source_id for source_id in chapter_query["source_ids"]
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
                prior["chapter_ids"] = list(dict.fromkeys([
                    *prior.get("chapter_ids", []),
                    *source.get("chapter_ids", []),
                ]))
    session.provider_id = next(
        (item.get("provider_id") for item in ranked_sources if item.get("provider_id")),
        session.provider_id,
    )
    session.status = "complete" if ranked_sources else _result_status(results)
    session.error_type = next(
        (
            result["session"].error_type
            for result in results
            if result["session"].error_type
        ),
        None,
    )
    evidence = ai.bd.tools.web_search.domain.to_retrieval_evidence(ranked_sources)
    return {result_key: {
        "status": session.status,
        "source": "web_search",
        "evidence": evidence,
        "queries": session.queries,
        "chapter_queries": chapter_queries,
        "chapters_considered": len(targets),
        "chapters_searched": len(selected),
        "chapters_skipped_by_budget": max(0, len(targets) - len(selected)),
        "error_type": session.error_type,
    }}


def _result_status(results: list[dict[str, Any]]) -> str:
    statuses = [str(result["status"]) for result in results]
    if statuses and all(status == "no_results" for status in statuses):
        return "no_results"
    if "unsupported_provider" in statuses:
        return "unsupported_provider"
    if any(status in statuses for status in ("unavailable", "query_limit", "invalid_query")):
        return "unavailable"
    if "disabled" in statuses:
        return "disabled"
    return "no_results"
