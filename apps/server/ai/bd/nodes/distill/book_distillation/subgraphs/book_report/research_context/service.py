"""Gather optional external research and persist its attributed context."""
from __future__ import annotations
import ai
import domains
from ....... import graphs, skills

import json
import logging
from typing import Any


logger = logging.getLogger(__name__)


def _web_search_research_hints(state: dict[str, Any]) -> list[dict[str, str]]:
    """Bound retrieval results so the Research Analyst can verify promising search leads."""
    result = state.get("web_search_result")
    records = result.get("evidence") if isinstance(result, dict) else None
    if not isinstance(records, list):
        return []
    hints = []
    chapter_titles = {
        item.get("chapter_id"): item.get("title")
        for item in result.get("chapter_queries", [])
        if isinstance(item, dict)
        and isinstance(item.get("chapter_id"), str)
        and isinstance(item.get("title"), str)
    } if isinstance(result, dict) and isinstance(result.get("chapter_queries"), list) else {}
    hint_limit = domains.bd.distill.ai.params.WEB_SEARCH_MAX_RESEARCH_HINTS
    if len(records) > hint_limit:
        # Preserve at least one lead from every chapter when the hint budget allows;
        # then fill the remaining slots in result order. Search output is already
        # bounded per chapter, so this avoids over-representing a few early chapters.
        selected_indexes: list[int] = []
        selected_index_set: set[int] = set()
        covered_chapter_ids: set[str] = set()
        for chapter_id in chapter_titles:
            if chapter_id in covered_chapter_ids:
                continue
            for index, record in enumerate(records):
                citation = record.get("citation") if isinstance(record, dict) else None
                chapter_ids = citation.get("chapter_ids") if isinstance(citation, dict) else None
                if isinstance(chapter_ids, list) and chapter_id in chapter_ids:
                    if index not in selected_index_set:
                        selected_indexes.append(index)
                        selected_index_set.add(index)
                    covered_chapter_ids.update(
                        item for item in chapter_ids if isinstance(item, str)
                    )
                    break
            if len(selected_indexes) >= hint_limit:
                break
        for index in range(len(records)):
            if len(selected_indexes) >= hint_limit:
                break
            if index not in selected_index_set:
                selected_indexes.append(index)
                selected_index_set.add(index)
        records = [records[index] for index in selected_indexes]
    for record in records:
        if not isinstance(record, dict):
            continue
        text = record.get("text")
        if not isinstance(text, str) or not text.strip():
            continue
        hint = {"text": text[:800]}
        citation = record.get("citation")
        for key in ("id", "title", "url"):
            value = record.get(key)
            if (
                key in {"title", "url"}
                and not isinstance(value, str)
                and isinstance(citation, dict)
            ):
                value = citation.get(key)
            if isinstance(value, str) and value.strip():
                hint[key] = value[:500]
        chapter_ids = citation.get("chapter_ids") if isinstance(citation, dict) else None
        if isinstance(chapter_ids, list):
            hint["chapter_ids"] = ", ".join(
                str(chapter_id)[:100]
                for chapter_id in chapter_ids
                if isinstance(chapter_id, str)
            )[:500]
            chapter_labels = [chapter_titles.get(chapter_id) for chapter_id in chapter_ids]
            hint["chapter_titles"] = "; ".join(
                label for label in chapter_labels if isinstance(label, str)
            )[:500]
        hints.append(hint)
    return hints


async def _write_research_context(
    dependencies: graphs.distill.book_distillation.entities.DistillDependencies,
    state: dict[str, Any],
    synthesis: domains.bd.distill.ai.schemas.BookSynthesis,
) -> str:
    key = domains.bd.distill.ai.keys.research_context_key(state["book_id"], state["run_id"])
    if await dependencies.storage.exists(key):
        context = domains.bd.distill.ai.schemas.ResearchContext.model_validate_json(
            await dependencies.storage.read_text(key),
        )
        return key

    if not dependencies.research_enabled:
        context = domains.bd.distill.ai.schemas.ResearchContext(status = "disabled")
    else:
        title = str(state.get("title") or "Book")
        search_session = dependencies.research_search_session
        analysis = None
        analysis_error_type = None
        retrieval_context = None
        if not isinstance(state.get("web_search_result"), dict):
            retrieval_context = await domains.bd.distill.ai.retrieval_context.service.read_persisted_retrieval_context(
                dependencies.storage,
                state["book_id"],
                state["run_id"],
            )
        if isinstance(retrieval_context, dict):
            state = {**state, **retrieval_context}
        web_search_result = state.get("web_search_result")
        if isinstance(web_search_result, dict):
            queries = web_search_result.get("queries")
            evidence = web_search_result.get("evidence")
            if isinstance(queries, list):
                search_session.max_queries = max(search_session.max_queries, len(queries))
            if isinstance(evidence, list):
                search_session.max_sources = max(search_session.max_sources, len(evidence))
        ai.bd.tools.web_search.service.restore_search_session(
            search_session,
            state.get("web_search_result"),
        )
        try:
            research_payload = {
                "book_title": title,
                "book_synthesis": domains.bd.distill.ai.synthesize.domain.book_summary(synthesis),
                "preliminary_search_results": _web_search_research_hints(state),
                "preliminary_search_results_instructions": (
                    "Treat preliminary results as unverified leads. Open or search the full sources through your configured tools "
                    "and cite only sources and quotations captured in the current Search MCP session. Each result carries "
                    "chapter_ids and chapter_titles; assign findings to the supported chapter IDs in chapter_ids. Use an "
                    "empty chapter_ids list only for a genuinely cross-chapter finding. Do not use external sources as "
                    "evidence for claims made by the book."
                ),
            }
            with domains.settings.llm_counter.service.llm_context(
                ns = "bd", run_id = state["run_id"], node_id = "research_analyst", stage = "distill",
            ):
                result = await domains.settings.chat.service.resilient_ainvoke(
                    lambda: dependencies.research_analyst.ainvoke({
                        "messages": [{
                            "role": "user",
                            "content": json.dumps(research_payload, ensure_ascii = False),
                        }],
                        "files": skills.service.files_for("distill_research_analyst"),
                    }, config = {
                        "callbacks": [domains.settings.llm_counter.service.LLMCounterCallback()],
                    }, context = search_session),
                    attempts = domains.bd.distill.ai.params.OPTIONAL_RESEARCH_PROVIDER_ATTEMPTS,
                    wait_base_s = domains.bd.distill.ai.params.AGENT_CALL_RETRY_WAIT_BASE_S,
                )
            analysis = domains.bd.distill.ai.domain.structured_model_from_agent_result(
                result,
                domains.bd.distill.ai.schemas.ResearchAnalysisOutput,
            )
        except Exception as error:  # noqa: BLE001 — optional external research never fails Distill.
            analysis_error_type = type(error).__name__
            logger.warning(
                "[bd-distill] research analyst unavailable; retaining collected Search MCP sources "
                "run=%s error_type=%s error=%s",
                state["run_id"],
                type(error).__name__,
                str(error)[:400],
            )

        sources = [
            domains.bd.distill.ai.schemas.ResearchSource.model_validate(item)
            for item in search_session.sources.values()
        ]
        allowed_source_ids = {source.source_id for source in sources}
        source_by_id = {source.source_id: source for source in sources}
        readable_source_ids = {
            source_id for source_id in search_session.source_texts
            if source_id in allowed_source_ids
        }
        research_status = search_session.status
        if not search_session.queries and not sources:
            research_status = "unavailable"
            analysis_error_type = analysis_error_type or "NoSearchQueriesExecuted"
        elif research_status == "disabled":
            research_status = "unavailable"
            analysis_error_type = analysis_error_type or "SearchDisabledDuringEnabledRun"
        findings = []
        if isinstance(analysis, domains.bd.distill.ai.schemas.ResearchAnalysisOutput):
            for finding in analysis.findings:
                quote_source_ids = {quote.source_id for quote in finding.evidence_quotes}
                valid_quotes = all(
                    quote.source_id in finding.source_ids
                    and quote.source_id in readable_source_ids
                    and domains.bd.distill.ai.domain.external_quote_is_supported(
                        quote.quote,
                        search_session.source_texts[quote.source_id],
                    )
                    for quote in finding.evidence_quotes
                )
                if (
                    finding.source_ids
                    and set(finding.source_ids) <= readable_source_ids
                    and quote_source_ids == set(finding.source_ids)
                    and finding.evidence_quotes
                    and valid_quotes
                    and set(finding.chapter_ids) <= {
                        chapter_id
                        for source_id in finding.source_ids
                        for chapter_id in source_by_id[source_id].chapter_ids
                    }
                ):
                    inferred_chapter_ids = {
                        chapter_id
                        for source_id in finding.source_ids
                        for chapter_id in source_by_id[source_id].chapter_ids
                    }
                    chapter_ids = finding.chapter_ids or (
                        list(inferred_chapter_ids) if len(inferred_chapter_ids) == 1 else []
                    )
                    findings.append(finding.model_copy(update = {
                        "chapter_ids": sorted(chapter_ids),
                    }))
            if len(findings) != len(analysis.findings):
                logger.warning(
                    "[bd-distill] omitted external findings without verified full-source quotations run=%s",
                    state["run_id"],
                )
        context = domains.bd.distill.ai.schemas.ResearchContext(
            status = research_status,
            provider_id = search_session.provider_id,
            queries = search_session.queries,
            sources = sources,
            findings = findings,
            chapters_considered = _count(state.get("web_search_result"), "chapters_considered"),
            chapters_searched = _count(state.get("web_search_result"), "chapters_searched"),
            chapters_with_sources = _chapters_with_sources(state.get("web_search_result")),
            chapters_skipped_by_budget = _count(state.get("web_search_result"), "chapters_skipped_by_budget"),
            chapter_results = _chapter_results(state.get("web_search_result")),
            error_type = search_session.error_type or analysis_error_type,
        )
    await dependencies.storage.write(
        key,
        domains.bd.distill.ai.domain.json_body(context.model_dump(mode = "json")),
        content_type = domains.bd.distill.ai.params.JSON_TYPE,
    )
    return key


def _count(value: Any, key: str) -> int:
    if not isinstance(value, dict):
        return 0
    count = value.get(key)
    return count if type(count) is int and count >= 0 else 0


def _chapter_results(value: Any) -> list[domains.bd.distill.ai.schemas.ResearchChapterResult]:
    if not isinstance(value, dict):
        return []
    raw_results = value.get("chapter_queries")
    if not isinstance(raw_results, list):
        return []
    results = []
    for item in raw_results:
        if not isinstance(item, dict):
            continue
        try:
            results.append(domains.bd.distill.ai.schemas.ResearchChapterResult.model_validate(item))
        except Exception:  # noqa: BLE001 — malformed optional search metadata must not block report publication.
            continue
    return results


def _chapters_with_sources(value: Any) -> int:
    explicit = _count(value, "chapters_with_sources")
    if explicit or not isinstance(value, dict):
        return explicit
    return sum(bool(item.source_ids) for item in _chapter_results(value))


async def research_context(
    dependencies: graphs.distill.book_distillation.entities.DistillDependencies,
    state: dict[str, Any],
) -> dict[str, Any]:
    await graphs.service.report_node_work_plan(
        dependencies.progress_callback,
        "research_context",
        1,
    )
    await graphs.service.report_node_item_progress(
        dependencies.progress_callback,
        "research_context",
        "research_context",
        "running",
        total_count = 1,
    )
    if dependencies.research_enabled:
        await graphs.service.report(
            dependencies.progress_callback,
            kind = "activity",
            node = "research_context",
            current_task = "Gathering dated external context",
        )
    synthesis_record = json.loads(await dependencies.storage.read_text(state["book_synthesis_key"]))
    synthesis = domains.bd.distill.ai.schemas.BookSynthesis.model_validate(synthesis_record["synthesis"])
    # Research uses the source-only book summary regardless of the separately authored decision brief.
    synthesis = synthesis.model_copy(update = {"decision_brief": None})
    key = await _write_research_context(dependencies, state, synthesis)
    await graphs.service.report_node_item_progress(
        dependencies.progress_callback,
        "research_context",
        "research_context",
        "done",
        total_count = 1,
    )
    return {"research_context_key": key}


