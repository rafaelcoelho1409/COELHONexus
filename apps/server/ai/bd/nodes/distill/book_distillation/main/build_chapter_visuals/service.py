"""Build and validate visual artifacts for saved chapter guides."""
from __future__ import annotations
import domains
from ...... import graphs

import hashlib
import json
import logging
from typing import Any


logger = logging.getLogger(__name__)


def _spread_indexes(item_count: int, maximum: int) -> list[int]:
    """Select stable positions across an ordered sequence."""
    if maximum < 1:
        return []
    if item_count <= maximum:
        return list(range(item_count))
    if maximum == 1:
        return [item_count // 2]
    return sorted({
        round(index * (item_count - 1) / (maximum - 1))
        for index in range(maximum)
    })


async def _build_visual_artifacts(
    dependencies: graphs.distill.book_distillation.entities.DistillDependencies,
    run_id: str,
    payload: dict[str, Any],
) -> domains.bd.distill.ai.schemas.VisualArtifactOutput:
    """Build one typed visual proposal; ToolStrategy owns schema repair."""
    try:
        with domains.settings.llm_counter.service.llm_context(
            ns = "bd",
            run_id = run_id,
            node_id = "visual_artifact_builder",
            stage = "distill",
        ):
            result = await domains.settings.chat.service.resilient_ainvoke(
                lambda: dependencies.visual_artifact_builder.ainvoke({
                    "messages": [{
                        "role": "user",
                        "content": json.dumps(payload, ensure_ascii = False),
                    }],
                }, config = {
                    "callbacks": [domains.settings.llm_counter.service.LLMCounterCallback()],
                }),
                attempts = domains.bd.distill.ai.params.AGENT_CALL_ATTEMPTS,
                wait_base_s = domains.bd.distill.ai.params.AGENT_CALL_RETRY_WAIT_BASE_S,
            )
    except Exception as error:
        if domains.settings.chat.domain.is_transient_provider_error(error):
            raise
        raise ValueError("visual-artifact builder failed to return structured output") from error
    visuals = domains.bd.distill.ai.domain.structured_model_from_agent_result(
        result,
        domains.bd.distill.ai.schemas.VisualArtifactOutput,
    )
    if isinstance(visuals, domains.bd.distill.ai.schemas.VisualArtifactOutput):
        return visuals
    raise ValueError("visual-artifact DeepAgent returned no valid VisualArtifactOutput")


def _visual_prompt_units(
    units: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Select source-grounded units across the chapter and keep their exact quotes."""
    limit = domains.bd.distill.ai.params.CHAPTER_VISUAL_MAX_UNITS
    units = [units[index] for index in _spread_indexes(len(units), limit)]
    fields = (
        "learning_unit_id",
        "kind",
        "title",
        "attribution",
    )
    return [
        {
            **{field: unit[field] for field in fields if field in unit},
            "claim": str(unit.get("claim", ""))[:600],
            "explanation": str(unit.get("explanation", ""))[:700],
            "evidence": unit.get("evidence", [])[:2],
        }
        for unit in units
    ]


def _visual_prompt_synthesis(
    syntheses: list[domains.bd.distill.ai.schemas.ChapterSynthesis],
) -> dict[str, Any]:
    """Build a compact cross-part guide context for the one chapter visual call."""
    maximum_parts = domains.bd.distill.ai.params.CHAPTER_VISUAL_MAX_PARTS
    selected_indexes = _spread_indexes(len(syntheses), maximum_parts)
    selected_syntheses = [syntheses[index] for index in selected_indexes]
    maximum_items = domains.bd.distill.ai.params.CHAPTER_VISUAL_MAX_GUIDE_ITEMS
    return {
        "overview_by_part": [
            {
                "part": index + 1,
                "overview": synthesis.overview[:700],
            }
            for index, synthesis in zip(selected_indexes, selected_syntheses, strict = True)
        ],
        "lessons": [
            {
                "title": item.title,
                "explanation": item.explanation[:600],
                "learning_unit_ids": item.learning_unit_ids,
            }
            for synthesis in selected_syntheses
            for item in synthesis.lessons
        ][:maximum_items],
        "open_questions": [
            {
                "title": item.title,
                "explanation": item.explanation[:400],
                "learning_unit_ids": item.learning_unit_ids,
            }
            for synthesis in selected_syntheses
            for item in synthesis.open_questions
        ][:maximum_items],
        "learning_objectives": [
            {
                "objective_id": item.objective_id,
                "outcome": item.outcome[:350],
                "learning_unit_ids": item.learning_unit_ids,
            }
            for synthesis in selected_syntheses
            for item in synthesis.learning_objectives
        ][:maximum_items],
        "practice_items": [
            {
                "question": item.question[:350],
                "answer": item.answer[:500],
                "learning_unit_ids": item.learning_unit_ids,
            }
            for synthesis in selected_syntheses
            for item in synthesis.practice_items
        ][:maximum_items],
    }


async def _research_visual_findings(
    storage: Any,
    state: dict[str, Any],
    chapter_id: str,
) -> tuple[list[domains.bd.distill.ai.schemas.ResearchFinding], str | None]:
    """Select chapter-matched findings already verified against retrieved full text."""
    key = state.get("research_context_key") or domains.bd.distill.ai.keys.research_context_key(
        state["book_id"],
        state["run_id"],
    )
    try:
        if not await storage.exists(key):
            return [], None
        context = domains.bd.distill.ai.schemas.ResearchContext.model_validate_json(
            await storage.read_text(key),
        )
    except Exception as error:  # noqa: BLE001 — optional external visuals must not fail the chapter guide.
        logger.warning(
            "[bd-distill] verified research context unavailable for visuals chapter=%s error_type=%s",
            chapter_id,
            type(error).__name__,
        )
        return [], f"Verified current-context visuals were unavailable ({type(error).__name__})."

    full_text_source_ids = {
        source.source_id
        for source in context.sources
        if source.full_text_sha256 is not None
    }
    findings = []
    seen = set()
    for finding in context.findings:
        source_ids = set(finding.source_ids)
        quoted_source_ids = {quote.source_id for quote in finding.evidence_quotes}
        if (
            chapter_id not in finding.chapter_ids
            or not source_ids
            or not source_ids <= full_text_source_ids
            or quoted_source_ids != source_ids
        ):
            continue
        identity = (finding.title, tuple(finding.source_ids), tuple(finding.chapter_ids))
        if identity in seen:
            continue
        seen.add(identity)
        findings.append(finding)
        if len(findings) >= domains.bd.distill.ai.params.RESEARCH_VISUAL_FINDINGS_PER_CHAPTER:
            break
    return findings, None


async def build_chapter_visuals(
    dependencies: graphs.distill.book_distillation.entities.DistillDependencies,
    state: dict[str, Any],
) -> dict[str, Any]:
    """Build and validate one visual set after all guide parts are durably saved."""
    storage = dependencies.storage
    logical_chapter = state.get("logical_chapter")
    if logical_chapter is None:
        ref = state["chapter_ref"]
        logical_chapter = {
            "chapter_id": ref.get("structure_id", ref["chapter_id"]),
            "title": ref.get("title", "Chapter"),
            "section_path": ref["section_path"],
            "first_page": ref["first_page"],
            "last_page": ref["last_page"],
            "unit_ids": ref["unit_ids"],
            "chapter_refs": [ref],
        }
    refs = logical_chapter["chapter_refs"]
    if not refs:
        raise ValueError("a logical chapter has no synthesized guide parts")
    artifacts = []
    for ref in refs:
        artifact = json.loads(await storage.read_text(ref["artifact_key"]))
        if artifact.get("unit_ids") != ref["unit_ids"]:
            raise ValueError("an immutable chapter report key has conflicting learning-unit IDs")
        status = artifact.get("visuals_status")
        if status not in {None, "pending", "complete", "empty", "unavailable"}:
            raise ValueError("chapter visual artifact has an unknown generation status")
        artifacts.append((ref, artifact))
    if all(artifact.get("visuals_status") in {None, "complete", "empty", "unavailable"}
           for _, artifact in artifacts):
        return {"completed_chapters": refs}

    chapter_inputs = [
        json.loads(await storage.read_text(ref["input_key"]))
        for ref in refs
    ]
    all_unit_sources = [
        source
        for ref in refs
        for source in ref.get("unit_sources", [])
    ]
    units = await domains.bd.distill.ai.synthesize.service.read_learning_units(
        storage,
        state["book_id"],
        state["run_id"],
        logical_chapter["unit_ids"],
        all_unit_sources or [
            source
            for chapter_input in chapter_inputs
            for source in chapter_input.get("unit_sources", [])
        ],
    )
    visual_units = _visual_prompt_units(units)
    allowed_ids = {unit["learning_unit_id"] for unit in visual_units}
    syntheses = [
        domains.bd.distill.ai.schemas.ChapterSynthesis.model_validate(artifact["synthesis"])
        for _, artifact in artifacts
    ]
    visual_fields = ("source_figures", "diagrams", "equations", "charts", "timelines", "maps")
    text_synthesis = domains.bd.distill.ai.schemas.ChapterSynthesis.model_validate({
        **syntheses[0].model_dump(mode = "python"),
        **{field: [] for field in visual_fields},
    })
    source_figures = list(dict.fromkeys(
        (figure.get("figure_name"), figure.get("page_number"))
        for chapter_input in chapter_inputs
        for figure in chapter_input.get("source_figures", [])
        if isinstance(figure, dict)
        and isinstance(figure.get("figure_name"), str)
        and type(figure.get("page_number")) is int
    ))
    visual_request: dict[str, Any] = {
        "section": {
            "title": logical_chapter["title"],
            "section_path": logical_chapter["section_path"],
            "first_page": logical_chapter["first_page"],
            "last_page": logical_chapter["last_page"],
            "subsection_paths": [
                list(path)
                for path in dict.fromkeys(
                    tuple(path)
                    for chapter_input in chapter_inputs
                    for path in chapter_input.get("subsection_paths", [])
                    if isinstance(path, list) and all(isinstance(item, str) for item in path)
                )
            ],
            "source_figures": [
                {"figure_name": name, "page_number": page_number}
                for name, page_number in source_figures
            ],
        },
        "chapter_synthesis": _visual_prompt_synthesis(syntheses),
        "learning_units": visual_units,
        "allowed_learning_unit_ids": sorted(allowed_ids),
    }
    research_visual_findings, research_visual_issue = await _research_visual_findings(
        storage,
        state,
        logical_chapter["chapter_id"],
    )
    visual_review_flags: list[str] = []
    if research_visual_issue:
        visual_review_flags.append(research_visual_issue)
    source_page_by_number = {
        page["page_number"]: page
        for page in state.get("source_pages", [])
        if isinstance(page, dict) and type(page.get("page_number")) is int
    }
    candidate_figures = set(source_figures)
    verified_source_text_by_page: dict[int, str] = {}
    source_figure_context = []
    for figure_name, page_number in sorted(
        (item for item in candidate_figures if isinstance(item[0], str) and type(item[1]) is int),
        key = lambda item: (item[1], item[0]),
    ):
        source_page = source_page_by_number.get(page_number)
        if source_page is None or figure_name not in source_page.get("figures", []):
            continue
        source_text = verified_source_text_by_page.get(page_number)
        if source_text is None:
            try:
                source_text = await storage.read_text(source_page["source_key"])
            except Exception as error:  # noqa: BLE001 — source figures are optional.
                visual_review_flags.append(
                    f"Source figure context on page {page_number} was unavailable ({type(error).__name__})."
                )
                continue
            if hashlib.sha256(source_text.encode("utf-8")).hexdigest() != source_page["source_sha256"]:
                visual_review_flags.append(
                    f"Source figure context on page {page_number} was omitted because its source hash changed."
                )
                continue
            verified_source_text_by_page[page_number] = source_text
        position = source_text.find(figure_name)
        start = max(0, position - 700) if position >= 0 else 0
        end = min(len(source_text), position + 1100) if position >= 0 else min(len(source_text), 1800)
        source_figure_context.append({
            "figure_name": figure_name,
            "page_number": page_number,
            "text": source_text[start:end],
        })
        if len(source_figure_context) == 12:
            break
    visual_request["source_figure_context"] = source_figure_context

    async def retain_verified_source_figures(
        visuals: domains.bd.distill.ai.schemas.VisualArtifactOutput,
    ) -> domains.bd.distill.ai.schemas.VisualArtifactOutput:
        selected = []
        seen = set()
        for figure in visuals.source_figures:
            identity = (figure.figure_name, figure.page_number)
            source_page = source_page_by_number.get(figure.page_number)
            if (
                identity not in candidate_figures
                or identity in seen
                or not set(figure.learning_unit_ids) <= allowed_ids
                or source_page is None
                or figure.figure_name not in source_page.get("figures", [])
            ):
                visual_review_flags.append(
                    f"An unverified source figure on page {figure.page_number} was omitted."
                )
                continue
            source_text = verified_source_text_by_page.get(figure.page_number)
            if source_text is None:
                try:
                    source_text = await storage.read_text(source_page["source_key"])
                except Exception as error:  # noqa: BLE001 — optional figures cannot block other visuals.
                    visual_review_flags.append(
                        f"A source figure on page {figure.page_number} was omitted ({type(error).__name__})."
                    )
                    continue
                if hashlib.sha256(source_text.encode("utf-8")).hexdigest() != source_page["source_sha256"]:
                    visual_review_flags.append(
                        f"A source figure on page {figure.page_number} was omitted because its source page hash changed."
                    )
                    continue
                verified_source_text_by_page[figure.page_number] = source_text
            if not domains.bd.distill.ai.domain.quote_is_supported(figure.caption, source_text):
                visual_review_flags.append(
                    f"A source figure on page {figure.page_number} was omitted because its caption was not found verbatim."
                )
                continue
            seen.add(identity)
            selected.append(figure.model_dump(mode = "python"))
        return domains.bd.distill.ai.schemas.VisualArtifactOutput.model_validate({
            **visuals.model_dump(mode = "python"),
            "source_figures": selected,
        })

    await graphs.service.report(
        dependencies.progress_callback,
        kind = "activity",
        node = "build_chapter_visuals",
        current_task = f"Building visuals: {logical_chapter['title']}",
    )
    visual_generation_unavailable = False
    try:
        visual_output = await _build_visual_artifacts(
            dependencies,
            state["run_id"],
            visual_request,
        )
        visual_output = await retain_verified_source_figures(visual_output)
    except Exception as error:  # noqa: BLE001 — optional visuals cannot invalidate the saved chapter guide.
        visual_generation_unavailable = True
        visual_review_flags.append(
            f"Visual generation was unavailable ({type(error).__name__}); the chapter guide remains text-only."
        )
        logger.warning(
            "[bd-distill] optional visual generation failed; retaining text-only chapter "
            "chapter=%s error_type=%s",
            logical_chapter["chapter_id"],
            type(error).__name__,
        )
    synthesis = text_synthesis
    if not visual_generation_unavailable:
        synthesis = domains.bd.distill.ai.synthesize.domain.merge_visual_artifacts(synthesis, visual_output)
    visual_issues = domains.bd.distill.ai.synthesize.domain.visual_evidence_issues(synthesis, visual_units)
    if visual_issues:
        synthesis, omitted_visual_flags = domains.bd.distill.ai.synthesize.domain.omit_unsupported_visuals(
            synthesis, visual_issues,
        )
        visual_review_flags.extend(omitted_visual_flags)
        logger.warning(
            "[bd-distill] omitted unsupported chapter visuals chapter=%s items=%s",
            logical_chapter["chapter_id"],
            visual_review_flags,
        )
    visual_count = sum(len(getattr(synthesis, field)) for field in (
        "diagrams",
        "equations",
        "charts",
        "timelines",
        "maps",
        "source_figures",
    )) + len(research_visual_findings)
    visuals_status = (
        "complete"
        if visual_count
        else "unavailable"
        if visual_generation_unavailable
        else "empty"
    )
    for index, (ref, artifact) in enumerate(artifacts):
        part_synthesis = domains.bd.distill.ai.schemas.ChapterSynthesis.model_validate(artifact["synthesis"])
        part_synthesis = domains.bd.distill.ai.schemas.ChapterSynthesis.model_validate({
            **part_synthesis.model_dump(mode = "python"),
            **{field: [] for field in visual_fields},
        })
        if index == 0:
            part_synthesis = synthesis
        artifact.update({
            "synthesis": part_synthesis.model_dump(mode = "json"),
            "research_visual_findings": (
                [finding.model_dump(mode = "json") for finding in research_visual_findings]
                if index == 0
                else []
            ),
            "visual_review_flags": list(dict.fromkeys(visual_review_flags)) if index == 0 else [],
            "visuals_status": visuals_status,
        })
        await storage.write(
            ref["artifact_key"],
            domains.bd.distill.ai.domain.json_body(artifact),
            content_type = domains.bd.distill.ai.params.JSON_TYPE,
        )
    return {"completed_chapters": refs}
