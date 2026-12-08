"""Write a separate, source-cited decision brief from the whole-book synthesis."""

from __future__ import annotations
import domains
from ....... import graphs, skills

import json
import logging
from typing import Any


logger = logging.getLogger(__name__)


async def write_decision_brief(
    dependencies: graphs.distill.book_distillation.entities.DistillDependencies,
    state: dict[str, Any],
) -> dict[str, Any]:
    await graphs.service.report_node_work_plan(
        dependencies.progress_callback,
        "write_decision_brief",
        1,
    )
    await graphs.service.report_node_item_progress(
        dependencies.progress_callback,
        "write_decision_brief",
        "decision_brief",
        "running",
        total_count=1,
    )
    await graphs.service.report(
        dependencies.progress_callback,
        kind="activity",
        node="write_decision_brief",
        current_task="Writing source-cited recommendations",
    )
    decision_key = domains.bd.distill.ai.keys.decision_brief_key(
        state["book_id"], state["run_id"]
    )
    if await dependencies.storage.exists(decision_key):
        domains.bd.distill.ai.schemas.DecisionBriefOutput.model_validate_json(
            await dependencies.storage.read_text(decision_key),
        )
        await graphs.service.report_node_item_progress(
            dependencies.progress_callback,
            "write_decision_brief",
            "decision_brief",
            "done",
            total_count=1,
        )
        return {"decision_brief_key": decision_key}

    error_type = None
    try:
        decision = await _write_decision_brief(dependencies, state)
    except Exception as error:  # noqa: BLE001 — an optional brief must not block the Learning Guide.
        error_type = type(error).__name__
        logger.warning(
            "[bd-distill] decision-brief writer unavailable; publishing source-grounded book guide "
            "run=%s error_type=%s error=%s",
            state["run_id"],
            type(error).__name__,
            str(error)[:400],
        )
        decision = None

    await _save_decision_brief(
        dependencies,
        decision_key,
        domains.bd.distill.ai.schemas.DecisionBriefOutput(
            decision_brief=decision,
            error_type=error_type,
        ),
    )
    await graphs.service.report_node_item_progress(
        dependencies.progress_callback,
        "write_decision_brief",
        "decision_brief",
        "done",
        total_count=1,
    )
    return {"decision_brief_key": decision_key}


async def _save_decision_brief(
    dependencies: graphs.distill.book_distillation.entities.DistillDependencies,
    decision_key: str,
    output: domains.bd.distill.ai.schemas.DecisionBriefOutput,
) -> None:
    await dependencies.storage.write(
        decision_key,
        domains.bd.distill.ai.domain.json_body(output.model_dump(mode="json")),
        content_type=domains.bd.distill.ai.params.JSON_TYPE,
    )


async def _write_decision_brief(
    dependencies: graphs.distill.book_distillation.entities.DistillDependencies,
    state: dict[str, Any],
) -> domains.bd.distill.ai.schemas.BookDecisionBrief | None:
    """Write a cited brief without mutating the whole-book synthesis artifact."""
    synthesis_record = json.loads(
        await dependencies.storage.read_text(state["book_synthesis_key"])
    )
    synthesis = domains.bd.distill.ai.schemas.BookSynthesis.model_validate(
        synthesis_record["synthesis"]
    )
    synthesis = synthesis.model_copy(update={"decision_brief": None})
    allowed_ids = list(
        dict.fromkeys(
            [*synthesis.central_thesis_learning_unit_ids]
            + [
                unit_id
                for item in [
                    *synthesis.key_takeaways,
                    *synthesis.cross_chapter_connections,
                    *synthesis.limitations,
                ]
                for unit_id in item.learning_unit_ids
            ]
        )
    )
    allowed_id_set = set(allowed_ids)
    if not allowed_ids:
        logger.info(
            "[bd-distill] no cited whole-book evidence is available for a decision brief run=%s",
            state["run_id"],
        )
        return None
    chapter_refs = domains.bd.distill.ai.entities.merge_unique_chapter_refs(
        [],
        state.get("synthesized_chapters") or state.get("completed_chapters", []),
    )
    unit_sources = [
        source
        for ref in chapter_refs
        for source in ref.get("unit_sources", [])
        if source.get("learning_unit_id") in allowed_id_set
    ]
    research_key = state.get(
        "research_context_key"
    ) or domains.bd.distill.ai.keys.research_context_key(
        state["book_id"],
        state["run_id"],
    )
    if await dependencies.storage.exists(research_key):
        research_context = (
            domains.bd.distill.ai.schemas.ResearchContext.model_validate_json(
                await dependencies.storage.read_text(research_key),
            )
        )
    else:
        research_context = domains.bd.distill.ai.schemas.ResearchContext(
            status="disabled"
        )
    source_by_id = {source.source_id: source for source in research_context.sources}
    full_text_source_ids = {
        source.source_id
        for source in research_context.sources
        if source.full_text_sha256 is not None
    }
    usable_external_ids = {
        quote.source_id
        for finding in research_context.findings
        for quote in finding.evidence_quotes
        if quote.source_id in full_text_source_ids
    }
    units = await domains.bd.distill.ai.synthesize.service.read_learning_units(
        dependencies.storage,
        state["book_id"],
        state["run_id"],
        allowed_ids,
        unit_sources,
    )
    payload = {
        "book_synthesis": synthesis.model_dump(mode="json"),
        "allowed_learning_unit_ids": allowed_ids,
        "learning_units": units,
        "research_context": {
            "status": research_context.status,
            "sources": [
                {
                    "source_id": source_id,
                    "title": source_by_id[source_id].title,
                    "url": source_by_id[source_id].url,
                    "published_at": source_by_id[source_id].published_at,
                    "full_text_sha256": source_by_id[source_id].full_text_sha256,
                }
                for source_id in sorted(usable_external_ids)
            ],
            "findings": [
                finding.model_dump(mode="json")
                for finding in research_context.findings
                if set(finding.source_ids) <= usable_external_ids
            ],
        },
        "allowed_external_source_ids": sorted(usable_external_ids),
    }
    validation_issue = None
    for attempt in range(domains.bd.distill.ai.params.DECISION_BRIEF_OUTPUT_ATTEMPTS):
        attempt_payload = dict(payload)
        if validation_issue is not None:
            attempt_payload.update(
                response_retry=(
                    "The previous decision brief did not validate. Return exactly one complete "
                    "DecisionBriefOutput object, keep it concise, and cite only the allowed IDs. "
                    "Use decision_brief=null if no supported recommendation is possible."
                ),
                validation_issue=validation_issue[:700],
            )
        with domains.settings.llm_counter.service.llm_context(
            ns="bd",
            run_id=state["run_id"],
            node_id="decision_brief_writer",
            stage="distill",
        ):
            result = await domains.settings.chat.service.resilient_ainvoke(
                lambda attempt_payload=attempt_payload: (
                    dependencies.decision_brief_writer.ainvoke(
                        {
                            "messages": [
                                {
                                    "role": "user",
                                    "content": json.dumps(
                                        attempt_payload, ensure_ascii=False
                                    ),
                                }
                            ],
                            "files": skills.service.files_for(
                                "distill_decision_brief_writer"
                            ),
                        },
                        config={
                            "callbacks": [
                                domains.settings.llm_counter.service.LLMCounterCallback()
                            ],
                        },
                    )
                ),
                attempts=domains.bd.distill.ai.params.AGENT_CALL_ATTEMPTS,
                wait_base_s=domains.bd.distill.ai.params.AGENT_CALL_RETRY_WAIT_BASE_S,
            )
        output = domains.bd.distill.ai.domain.structured_model_from_agent_result(
            result,
            domains.bd.distill.ai.schemas.DecisionBriefOutput,
        )
        if not isinstance(output, domains.bd.distill.ai.schemas.DecisionBriefOutput):
            validation_issue = (
                "The response was not a valid DecisionBriefOutput object."
            )
            continue
        decision = output.decision_brief
        if decision is None:
            return None

        cited_ids = set(decision.recommendation_learning_unit_ids)
        for item in [*decision.options, *decision.action_plan]:
            cited_ids.update(item.learning_unit_ids)
        cited_external_ids = set(decision.external_source_ids)
        for item in [*decision.options, *decision.action_plan]:
            cited_external_ids.update(item.external_source_ids)
        invalid_book_ids = cited_ids - set(allowed_ids)
        invalid_external_ids = cited_external_ids - usable_external_ids
        if not cited_ids or invalid_book_ids or invalid_external_ids:
            validation_issue = (
                "The response cited unavailable IDs: "
                f"book={sorted(invalid_book_ids)[:8]}, external={sorted(invalid_external_ids)[:8]}."
            )
            logger.warning(
                "[bd-distill] decision brief has unresolved citations run=%s attempt=%s/%s",
                state["run_id"],
                attempt + 1,
                domains.bd.distill.ai.params.DECISION_BRIEF_OUTPUT_ATTEMPTS,
            )
            continue
        return decision

    if validation_issue and "unavailable IDs" in validation_issue:
        logger.warning(
            "[bd-distill] omitted decision brief after bounded citation repair run=%s",
            state["run_id"],
        )
        return None
    raise TypeError(
        "decision-brief DeepAgent returned no valid DecisionBriefOutput after bounded repair"
    )
