"""Assemble, validate, and publish a citation-resolvable Learning Guide."""

from __future__ import annotations
import domains

import hashlib
import json
from dataclasses import dataclass
from collections.abc import Awaitable, Callable
from typing import Any


@dataclass(frozen=True, slots=True)
class _MergedChapterSynthesis:
    """Unbounded logical-chapter view assembled from bounded synthesis artifacts."""

    overview: str
    overview_attribution: str
    overview_learning_unit_ids: list[str]
    lessons: list[Any]
    open_questions: list[Any]
    learning_objectives: list[Any]
    practice_items: list[Any]
    source_figures: list[Any]
    diagrams: list[Any]
    equations: list[Any]
    charts: list[Any]
    timelines: list[Any]
    maps: list[Any]


def _chapter_display_titles(chapters: list[dict[str, Any]]) -> dict[str, str]:
    """Disambiguate repeated source headings with their structural parent path."""

    def chapter_order(chapter: dict[str, Any]) -> int:
        value = chapter.get("chapter_order")
        return value if type(value) is int else 2**31

    ordered = sorted(
        chapters,
        key=lambda item: (
            item["first_page"],
            item["last_page"],
            chapter_order(item),
            item["chapter_id"],
        ),
    )
    by_title: dict[str, list[dict[str, Any]]] = {}
    for chapter in ordered:
        normalized_title = " ".join(str(chapter["title"]).split()).casefold()
        by_title.setdefault(normalized_title, []).append(chapter)

    display_titles = {chapter["chapter_id"]: chapter["title"] for chapter in ordered}
    for repeated_chapters in by_title.values():
        if len(repeated_chapters) < 2:
            continue
        candidates = []
        for chapter in repeated_chapters:
            path = chapter.get("section_path", [])
            parent_path = list(path) if isinstance(path, list) else []
            if (
                parent_path
                and " ".join(str(parent_path[-1]).split()).casefold()
                == " ".join(str(chapter["title"]).split()).casefold()
            ):
                parent_path.pop()
            parent = " / ".join(
                str(part).strip() for part in parent_path if str(part).strip()
            )
            candidates.append(
                f"{parent} — {chapter['title']}" if parent else chapter["title"]
            )
        normalized_candidates = [
            " ".join(item.split()).casefold() for item in candidates
        ]
        if len(normalized_candidates) == len(set(normalized_candidates)):
            for chapter, candidate in zip(repeated_chapters, candidates, strict=True):
                display_titles[chapter["chapter_id"]] = candidate
            continue
        for index, chapter in enumerate(repeated_chapters, start=1):
            first_page = chapter["first_page"]
            last_page = chapter["last_page"]
            page_label = (
                f"page {first_page}"
                if first_page == last_page
                else f"pages {first_page}–{last_page}"
            )
            display_titles[chapter["chapter_id"]] = (
                f"{chapter['title']} (section {index}, {page_label})"
            )
    return display_titles


def _merge_chapter_syntheses(
    parts: list[tuple[dict[str, Any], domains.bd.distill.ai.schemas.ChapterSynthesis]],
) -> _MergedChapterSynthesis:
    """Combine chapter parts while namespacing objectives and exercises by their source part."""
    objective_ids_by_part: dict[str, dict[str, str]] = {}
    objectives = []
    for ref, synthesis in parts:
        objective_map = {}
        for objective in synthesis.learning_objectives:
            objective_id = domains.bd.distill.ai.domain.stable_id(
                ref["chapter_id"],
                "objective",
                objective.objective_id,
            )
            objective_map[objective.objective_id] = objective_id
            objectives.append(
                objective.model_copy(update={"objective_id": objective_id})
            )
        objective_ids_by_part[ref["chapter_id"]] = objective_map

    practices = []
    for ref, synthesis in parts:
        objective_map = objective_ids_by_part[ref["chapter_id"]]
        for practice in synthesis.practice_items:
            practices.append(
                practice.model_copy(
                    update={
                        "practice_id": domains.bd.distill.ai.domain.stable_id(
                            ref["chapter_id"],
                            "practice",
                            practice.practice_id,
                        ),
                        "objective_ids": [
                            objective_map[item] for item in practice.objective_ids
                        ],
                    }
                )
            )

    source_figures = []
    seen_figures = set()
    for _, synthesis in parts:
        for figure in synthesis.source_figures:
            identity = (figure.figure_name, figure.page_number)
            if identity not in seen_figures:
                seen_figures.add(identity)
                source_figures.append(figure)

    overviews = [
        synthesis.overview.strip()
        for _, synthesis in parts
        if synthesis.overview.strip()
    ]
    overview_ids = list(
        dict.fromkeys(
            unit_id
            for _, synthesis in parts
            for unit_id in synthesis.overview_learning_unit_ids
        )
    )
    if not overviews or not overview_ids:
        raise ValueError("merged chapter guide has no source-cited overview")
    return _MergedChapterSynthesis(
        overview="\n\n".join(overviews),
        overview_attribution=(
            "agent_inference"
            if any(
                synthesis.overview_attribution == "agent_inference"
                for _, synthesis in parts
            )
            else "book"
        ),
        overview_learning_unit_ids=overview_ids,
        lessons=[lesson for _, synthesis in parts for lesson in synthesis.lessons],
        open_questions=[
            question for _, synthesis in parts for question in synthesis.open_questions
        ],
        learning_objectives=objectives,
        practice_items=practices,
        source_figures=source_figures,
        diagrams=[item for _, synthesis in parts for item in synthesis.diagrams],
        equations=[item for _, synthesis in parts for item in synthesis.equations],
        charts=[item for _, synthesis in parts for item in synthesis.charts],
        timelines=[item for _, synthesis in parts for item in synthesis.timelines],
        maps=[item for _, synthesis in parts for item in synthesis.maps],
    )


async def _logical_chapters_from_state(
    storage: Any,
    state: dict[str, Any],
) -> list[dict[str, Any]]:
    """Read current logical references or group references from an older checkpoint."""
    report_chapters = state.get("report_chapters", [])
    if report_chapters and all(
        isinstance(item.get("chapter_refs"), list) for item in report_chapters
    ):
        return report_chapters

    part_refs = report_chapters or state.get("completed_chapters", [])
    groups: dict[str, dict[str, Any]] = {}
    for ref in part_refs:
        chapter_input = json.loads(await storage.read_text(ref["input_key"]))
        structure_id = chapter_input.get("structure_id")
        if not isinstance(structure_id, str) or not structure_id:
            structure_id = ref["chapter_id"]
        group = groups.setdefault(
            structure_id,
            {
                "chapter_id": structure_id,
                "structure_id": structure_id,
                "title": chapter_input.get("title", "Chapter").split(
                    " — Part ", maxsplit=1
                )[0],
                "section_path": ref["section_path"],
                "first_page": ref["first_page"],
                "last_page": ref["last_page"],
                "source_entry_id": chapter_input.get("source_entry_id"),
                "parent_entry_id": chapter_input.get("parent_entry_id"),
                "chapter_order": chapter_input.get("chapter_order"),
                "unit_ids": [],
                "chapter_refs": [],
                "review_flags": [],
                "uncovered_unit_ids": [],
            },
        )
        group["chapter_refs"].append(ref)
        group["unit_ids"].extend(ref["unit_ids"])
        group["first_page"] = min(group["first_page"], ref["first_page"])
        group["last_page"] = max(group["last_page"], ref["last_page"])
    for group in groups.values():
        group["chapter_refs"].sort(
            key=lambda ref: (ref["part_index"], ref["chapter_id"])
        )
        group["unit_ids"] = list(dict.fromkeys(group["unit_ids"]))
    return sorted(
        groups.values(),
        key=lambda item: (
            item["first_page"],
            item["last_page"],
            item["chapter_order"] if type(item.get("chapter_order")) is int else 2**31,
            item["chapter_id"],
        ),
    )


async def publish_report(
    storage: Any,
    state: dict[str, Any],
    review_report: Callable[
        [dict[str, Any]], Awaitable[domains.bd.distill.ai.schemas.ReportReviewOutput]
    ]
    | None = None,
    on_unit_progress: Callable[[str, str, int], Awaitable[None]] | None = None,
) -> dict[str, Any]:
    book_id = state["book_id"]
    run_id = state["run_id"]
    ingestion_ai_run_id = state["ingestion_ai_run_id"]
    source_pages = state.get("source_pages", [])
    source_page_by_number = {
        page["page_number"]: page
        for page in source_pages
        if isinstance(page, dict) and type(page.get("page_number")) is int
    }
    source_text_by_page: dict[int, str] = {}
    learning_units: dict[str, dict[str, Any]] = {}
    unit_refs = domains.bd.distill.ai.entities.merge_unique_unit_refs(
        [],
        state.get("completed_units", []),
    )
    total_units = len(unit_refs)
    for ref in unit_refs:
        if on_unit_progress is not None:
            await on_unit_progress(ref["unit_id"], "running", total_units)
        artifact_key = domains.bd.distill.ai.keys.learning_unit_key(
            book_id, run_id, ref["unit_id"]
        )
        artifact = json.loads(await storage.read_text(artifact_key))
        for lesson in artifact.get("lessons", []):
            unit_id = lesson.get("learning_unit_id")
            if isinstance(unit_id, str):
                learning_units[unit_id] = {
                    **lesson,
                    "chunk_id": artifact["unit_id"],
                    "source_key": artifact["source_key"],
                    "section_path": artifact.get("section_path", []),
                    "source_sha256": artifact["source_sha256"],
                }
        if on_unit_progress is not None:
            await on_unit_progress(ref["unit_id"], "done", total_units)
    if not learning_units:
        raise ValueError(
            "the Distill run has no source-grounded learning units to publish"
        )

    def source_refs(
        unit_ids: list[str],
    ) -> list[domains.bd.distill.ai.schemas.SourceRef]:
        refs = []
        seen = set()
        for unit_id in domains.bd.distill.ai.domain.validate_synthesis_unit_ids(
            unit_ids,
            set(learning_units),
        ):
            lesson = learning_units[unit_id]
            for evidence in lesson["evidence"]:
                identity = (
                    lesson["chunk_id"],
                    evidence["page_number"],
                    evidence["quote"],
                    lesson["attribution"],
                )
                if identity in seen:
                    continue
                seen.add(identity)
                refs.append(
                    domains.bd.distill.ai.schemas.SourceRef(
                        source_type=lesson["attribution"],
                        book_id=book_id,
                        extraction_run_id=state["extraction_run_id"],
                        ingestion_ai_run_id=ingestion_ai_run_id,
                        chunk_id=lesson["chunk_id"],
                        source_key=lesson["source_key"],
                        page_number=evidence["page_number"],
                        processed_page_number=lesson.get("processed_page_number"),
                        section_path=lesson.get("section_path", []),
                        source_sha256=lesson["source_sha256"],
                        quote=evidence["quote"],
                    )
                )
        return refs

    def attribution_for(model_attribution: str, unit_ids: list[str]) -> str:
        if model_attribution == "agent_inference" or any(
            learning_units[unit_id]["attribution"] == "agent_inference"
            for unit_id in domains.bd.distill.ai.domain.validate_synthesis_unit_ids(
                unit_ids,
                set(learning_units),
            )
        ):
            return "agent_inference"
        return "book"

    async def source_figure_validation_issue(
        figure: domains.bd.distill.ai.schemas.SelectedSourceFigure,
    ) -> str | None:
        """Validate optional figure metadata before adding it to the published report."""
        if not set(figure.learning_unit_ids) <= set(learning_units):
            return "its learning-unit references could not be resolved"
        source_page = source_page_by_number.get(figure.page_number)
        if (
            source_page is None
            or not isinstance(source_page.get("figures"), list)
            or figure.figure_name not in source_page["figures"]
        ):
            return "its page and filename could not be verified"
        if figure.page_number not in source_text_by_page:
            try:
                page_text = await storage.read_text(source_page["source_key"])
            except Exception:  # noqa: BLE001 — optional figures cannot block report publication.
                return "its source page text was unavailable"
            if hashlib.sha256(page_text.encode("utf-8")).hexdigest() != source_page.get(
                "source_sha256"
            ):
                return "its source page failed the integrity check"
            source_text_by_page[figure.page_number] = page_text
        if not domains.bd.distill.ai.domain.quote_is_supported(
            figure.caption,
            source_text_by_page[figure.page_number],
        ):
            return "its caption does not appear verbatim on the source page"
        return None

    def report_lesson(
        item: dict[str, Any],
    ) -> domains.bd.distill.ai.schemas.ReportLesson:
        unit_ids = item["learning_unit_ids"]
        refs = source_refs(unit_ids)
        supporting = [learning_units[unit_id] for unit_id in unit_ids]
        return domains.bd.distill.ai.schemas.ReportLesson(
            title=item["title"],
            explanation=item["explanation"],
            learning_unit_ids=item.get("learning_unit_ids", []),
            source_refs=refs,
            attribution=attribution_for(item.get("attribution", "book"), unit_ids),
            verification_status=(
                "verified"
                if all(unit["verification_status"] == "verified" for unit in supporting)
                else "unverified"
            ),
            confidence=min(unit["confidence"] for unit in supporting),
        )

    synthesis_record = json.loads(await storage.read_text(state["book_synthesis_key"]))
    book_synthesis = domains.bd.distill.ai.schemas.BookSynthesis.model_validate(
        synthesis_record["synthesis"]
    )
    decision_key = state.get(
        "decision_brief_key"
    ) or domains.bd.distill.ai.keys.decision_brief_key(book_id, run_id)
    decision_brief_error_type = None
    if await storage.exists(decision_key):
        decision_output = (
            domains.bd.distill.ai.schemas.DecisionBriefOutput.model_validate_json(
                await storage.read_text(decision_key),
            )
        )
        decision_brief_error_type = decision_output.error_type
        book_synthesis = book_synthesis.model_copy(
            update={"decision_brief": decision_output.decision_brief}
        )
    research_key = state.get(
        "research_context_key"
    ) or domains.bd.distill.ai.keys.research_context_key(book_id, run_id)
    research_context = domains.bd.distill.ai.schemas.ResearchContext(status="disabled")
    if await storage.exists(research_key):
        research_context = (
            domains.bd.distill.ai.schemas.ResearchContext.model_validate_json(
                await storage.read_text(research_key),
            )
        )
    if state.get("research_enabled") is True and research_context.status == "disabled":
        research_context = research_context.model_copy(
            update={
                "status": "unavailable",
                "error_type": research_context.error_type
                or "ResearchConfigurationMismatch",
            }
        )
    full_text_source_ids = {
        source.source_id
        for source in research_context.sources
        if source.full_text_sha256 is not None
    }
    allowed_external_ids = {
        quote.source_id
        for finding in research_context.findings
        for quote in finding.evidence_quotes
        if quote.source_id in full_text_source_ids
    }
    all_unit_ids = set(learning_units)
    book_referenced_ids = set(book_synthesis.central_thesis_learning_unit_ids)
    for item in [
        *book_synthesis.key_takeaways,
        *book_synthesis.cross_chapter_connections,
        *book_synthesis.limitations,
    ]:
        book_referenced_ids.update(item.learning_unit_ids)
    decision = book_synthesis.decision_brief
    if decision is not None:
        book_referenced_ids.update(decision.recommendation_learning_unit_ids)
        for item in [*decision.options, *decision.action_plan]:
            book_referenced_ids.update(item.learning_unit_ids)
    if book_referenced_ids - all_unit_ids:
        raise ValueError(
            "the whole-book synthesis contains unresolved learning-unit citations"
        )

    decision_brief = None
    invalid_decision_external_refs = False
    if decision is not None:
        decision_external_ids = set(decision.external_source_ids)
        for item in [*decision.options, *decision.action_plan]:
            decision_external_ids.update(item.external_source_ids)
        invalid_decision_external_refs = bool(
            decision_external_ids - allowed_external_ids
        )
    if decision is not None and not invalid_decision_external_refs:
        recommendation_units = [
            learning_units[unit_id]
            for unit_id in decision.recommendation_learning_unit_ids
        ]
        decision_brief = domains.bd.distill.ai.schemas.DecisionBrief(
            decision_question=decision.decision_question,
            recommendation=domains.bd.distill.ai.schemas.ReportLesson(
                title="Recommended approach",
                explanation=decision.recommendation,
                source_refs=source_refs(decision.recommendation_learning_unit_ids),
                attribution=attribution_for(
                    decision.recommendation_attribution,
                    decision.recommendation_learning_unit_ids,
                ),
                verification_status=(
                    "verified"
                    if all(
                        unit["verification_status"] == "verified"
                        for unit in recommendation_units
                    )
                    else "unverified"
                ),
                confidence=min(unit["confidence"] for unit in recommendation_units),
                external_source_ids=decision.external_source_ids,
            ),
            options=[
                domains.bd.distill.ai.schemas.ReportDecisionOption(
                    title=item.title,
                    expected_outcome=item.expected_outcome,
                    tradeoffs=item.tradeoffs,
                    risks=item.risks,
                    attribution=attribution_for(
                        item.attribution, item.learning_unit_ids
                    ),
                    source_refs=source_refs(item.learning_unit_ids),
                    external_source_ids=item.external_source_ids,
                )
                for item in decision.options
            ],
            assumptions=decision.assumptions,
            risks=decision.risks,
            action_plan=[
                domains.bd.distill.ai.schemas.ReportActionStep(
                    sequence=item.sequence,
                    action=item.action,
                    rationale=item.rationale,
                    attribution=attribution_for(
                        item.attribution, item.learning_unit_ids
                    ),
                    prerequisites=item.prerequisites,
                    success_measure=item.success_measure,
                    source_refs=source_refs(item.learning_unit_ids),
                    external_source_ids=item.external_source_ids,
                )
                for item in decision.action_plan
            ],
        )

    chapters = []
    chapter_charts = []
    visual_review_notes = []
    citation_review_notes = []
    synthesis_review_notes = []
    coverage_review_notes = []
    logical_chapters = await _logical_chapters_from_state(storage, state)
    if not logical_chapters:
        raise ValueError("report publication has no completed logical chapters")
    logical_chapters.sort(
        key=lambda item: (
            item["first_page"],
            item["last_page"],
            item["chapter_order"] if type(item.get("chapter_order")) is int else 2**31,
            item["chapter_id"],
        )
    )
    display_titles = _chapter_display_titles(logical_chapters)
    expected_chapter_ids = {
        ref["structure_id"] for ref in state.get("chapter_group_refs", [])
    }
    actual_chapter_ids = {
        ref.get("structure_id")
        for ref in logical_chapters
        if isinstance(ref.get("structure_id"), str)
    }
    if expected_chapter_ids and actual_chapter_ids != expected_chapter_ids:
        raise ValueError(
            "report chapter groups do not match the prepared logical chapter plan"
        )

    expected_part_refs = {
        ref["chapter_id"]: ref
        for logical_chapter in logical_chapters
        for ref in logical_chapter.get("chapter_refs", [])
    }
    completed_chapter_refs = domains.bd.distill.ai.entities.merge_unique_chapter_refs(
        [],
        state.get("completed_chapters", []),
    )
    completed_part_ids = {ref["chapter_id"] for ref in completed_chapter_refs}
    if completed_part_ids and completed_part_ids != set(expected_part_refs):
        raise ValueError(
            "chapter visuals did not complete every planned synthesis part"
        )

    ordered_chapters = []
    for logical_chapter in logical_chapters:
        part_syntheses = []
        part_artifacts = []
        for ref in sorted(
            logical_chapter.get("chapter_refs", []),
            key=lambda item: (item["part_index"], item["chapter_id"]),
        ):
            artifact = json.loads(await storage.read_text(ref["artifact_key"]))
            if artifact.get("unit_ids") != ref["unit_ids"]:
                raise ValueError(
                    f"chapter part {ref['chapter_id']!r} has conflicting source units"
                )
            if artifact.get("visuals_status") not in (
                None,
                "complete",
                "empty",
                "unavailable",
            ):
                raise ValueError(
                    f"chapter visuals for part {ref['chapter_id']!r} are incomplete"
                )
            part_artifacts.append(artifact)
            part_syntheses.append(
                (
                    ref,
                    domains.bd.distill.ai.schemas.ChapterSynthesis.model_validate(
                        artifact["synthesis"],
                    ),
                )
            )
        if not part_artifacts:
            raise ValueError(
                f"logical chapter {logical_chapter['chapter_id']!r} has no synthesized parts"
            )
        merged_chapter = _merge_chapter_syntheses(part_syntheses)
        canonical_research_findings = {
            json.dumps(finding.model_dump(mode="json"), sort_keys=True): finding
            for finding in research_context.findings
        }
        research_visual_findings = []
        seen_research_visuals = set()
        for part_artifact in part_artifacts:
            candidates = part_artifact.get("research_visual_findings", [])
            if not isinstance(candidates, list):
                continue
            for candidate in candidates:
                try:
                    parsed = (
                        domains.bd.distill.ai.schemas.ResearchFinding.model_validate(
                            candidate
                        )
                    )
                    signature = json.dumps(
                        parsed.model_dump(mode="json"), sort_keys=True
                    )
                except Exception:  # noqa: BLE001 — malformed optional research visuals are omitted.
                    signature = ""
                finding = canonical_research_findings.get(signature)
                if (
                    finding is None
                    or logical_chapter["chapter_id"] not in finding.chapter_ids
                    or signature in seen_research_visuals
                ):
                    visual_review_notes.append(
                        f"Chapter {logical_chapter['title']}: an unverified current-context visual was omitted."
                    )
                    continue
                seen_research_visuals.add(signature)
                research_visual_findings.append(finding)
        display_title = display_titles.get(
            logical_chapter["chapter_id"], logical_chapter["title"]
        )
        statuses = {
            artifact.get("coverage_review_status", "unreviewed")
            for artifact in part_artifacts
        }
        coverage_status = (
            "review_required"
            if "review_required" in statuses
            else "unavailable"
            if "unavailable" in statuses
            else "assistant_reviewed"
            if "assistant_reviewed" in statuses
            else "deterministic_passed"
            if statuses == {"deterministic_passed"}
            else "unreviewed"
        )
        aggregate_artifact = {
            "chapter_id": logical_chapter["chapter_id"],
            "title": display_title,
            "visuals_status": (
                "unavailable"
                if any(
                    artifact.get("visuals_status") == "unavailable"
                    for artifact in part_artifacts
                )
                else "empty"
                if all(
                    artifact.get("visuals_status") == "empty"
                    for artifact in part_artifacts
                )
                else "complete"
            ),
            "coverage_review_status": coverage_status,
            "coverage_review_notes": list(
                dict.fromkeys(
                    note
                    for artifact in part_artifacts
                    for field in ("coverage_review_notes", "coverage_auto_repairs")
                    for note in artifact.get(field, [])
                    if isinstance(note, str) and note
                )
            )[:8],
            "visual_review_flags": list(
                dict.fromkeys(
                    flag
                    for artifact in part_artifacts
                    for flag in artifact.get("visual_review_flags", [])
                    if isinstance(flag, str) and flag
                )
            ),
            "citation_review_flags": list(
                dict.fromkeys(
                    flag
                    for artifact in part_artifacts
                    for flag in artifact.get("citation_review_flags", [])
                    if isinstance(flag, str) and flag
                )
            ),
            "synthesis_review_flags": list(
                dict.fromkeys(
                    flag
                    for artifact in part_artifacts
                    for flag in artifact.get("synthesis_review_flags", [])
                    if isinstance(flag, str) and flag
                )
            ),
        }
        ordered_chapters.append(
            (logical_chapter["first_page"], aggregate_artifact, merged_chapter)
        )
    ordered_chapters.sort(key=lambda item: item[0])
    if ordered_chapters and all(
        item[1].get("visuals_status") == "empty" for item in ordered_chapters
    ):
        visual_review_notes.append(
            "Visual generation completed, but no source-supported visual artifacts were selected for any chapter."
        )
    for _, artifact, chapter in ordered_chapters:
        visual_review_notes.extend(
            f"Chapter {artifact['title']}: {flag}"
            for flag in artifact.get("visual_review_flags", [])
            if isinstance(flag, str) and flag
        )
        citation_review_notes.extend(
            f"Chapter {artifact['title']}: {flag}"
            for flag in artifact.get("citation_review_flags", [])
            if isinstance(flag, str) and flag
        )
        synthesis_review_notes.extend(
            f"Chapter {artifact['title']}: {flag}"
            for flag in artifact.get("synthesis_review_flags", [])
            if isinstance(flag, str) and flag
        )
        coverage_review_notes.extend(
            f"Chapter {artifact['title']}: {flag}"
            for flag in artifact.get("coverage_review_notes", [])
            if isinstance(flag, str) and flag
        )
        diagrams = [
            diagram.model_copy(
                update={
                    "nodes": [
                        node.model_copy(
                            update={
                                "attribution": attribution_for(
                                    node.attribution, node.learning_unit_ids
                                ),
                            }
                        )
                        for node in diagram.nodes
                    ],
                    "edges": [
                        edge.model_copy(
                            update={
                                "attribution": attribution_for(
                                    edge.attribution, edge.learning_unit_ids
                                ),
                            }
                        )
                        for edge in diagram.edges
                    ],
                }
            )
            for diagram in chapter.diagrams
        ]
        equations = [
            equation.model_copy(
                update={
                    "attribution": attribution_for(
                        equation.attribution, equation.learning_unit_ids
                    ),
                }
            )
            for equation in chapter.equations
        ]
        maps = [
            map_spec.model_copy(
                update={
                    "geojson": map_spec.geojson.model_copy(
                        update={
                            "features": [
                                feature.model_copy(
                                    update={
                                        "properties": feature.properties.model_copy(
                                            update={
                                                "attribution": attribution_for(
                                                    feature.properties.attribution,
                                                    feature.properties.learning_unit_ids,
                                                ),
                                            }
                                        ),
                                    }
                                )
                                for feature in map_spec.geojson.features
                            ],
                        }
                    ),
                }
            )
            for map_spec in chapter.maps
        ]
        report_source_figures = []
        for item in chapter.source_figures:
            validation_issue = await source_figure_validation_issue(item)
            if validation_issue is not None:
                visual_review_notes.append(
                    f"Chapter {artifact['title']}: source figure {item.figure_name} on page "
                    f"{item.page_number} was omitted because {validation_issue}."
                )
                continue
            figure_bytes = (
                await domains.bd.ingestion.source.storage.service.read_figure(
                    storage,
                    book_id,
                    item.figure_name,
                    state["extraction_run_id"],
                )
            )
            if figure_bytes is None:
                visual_review_notes.append(
                    f"Chapter {artifact['title']}: source figure {item.figure_name} was unavailable during publication."
                )
                continue
            if not figure_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
                visual_review_notes.append(
                    f"Chapter {artifact['title']}: source figure {item.figure_name} was not a valid PNG."
                )
                continue
            report_source_figures.append(
                domains.bd.distill.ai.schemas.ReportSourceFigure(
                    figure_name=item.figure_name,
                    page_number=item.page_number,
                    caption=item.caption,
                    image_sha256=hashlib.sha256(figure_bytes).hexdigest(),
                    learning_unit_ids=item.learning_unit_ids,
                    source_refs=source_refs(item.learning_unit_ids),
                )
            )
        chapters.append(
            domains.bd.distill.ai.schemas.ReportSection(
                title=artifact["title"],
                chapter_id=artifact["chapter_id"],
                overview=chapter.overview,
                overview_attribution=attribution_for(
                    chapter.overview_attribution,
                    chapter.overview_learning_unit_ids,
                ),
                overview_source_refs=source_refs(chapter.overview_learning_unit_ids),
                lessons=[
                    report_lesson(item.model_dump(mode="json"))
                    for item in chapter.lessons
                ],
                open_questions=[
                    report_lesson(item.model_dump(mode="json"))
                    for item in chapter.open_questions
                ],
                learning_objectives=[
                    domains.bd.distill.ai.schemas.ReportLearningObjective(
                        objective_id=item.objective_id,
                        outcome=item.outcome,
                        kind=item.kind,
                        importance=item.importance,
                        learning_unit_ids=item.learning_unit_ids,
                        source_refs=source_refs(item.learning_unit_ids),
                    )
                    for item in chapter.learning_objectives
                ],
                practice_items=[
                    domains.bd.distill.ai.schemas.ReportPracticeItem(
                        practice_id=item.practice_id,
                        question=item.question,
                        answer=item.answer,
                        feedback=item.feedback,
                        kind=item.kind,
                        difficulty=item.difficulty,
                        objective_ids=item.objective_ids,
                        learning_unit_ids=item.learning_unit_ids,
                        source_refs=source_refs(item.learning_unit_ids),
                    )
                    for item in chapter.practice_items
                ],
                external_findings=[
                    finding
                    for finding in research_context.findings
                    if artifact["chapter_id"] in finding.chapter_ids
                ],
                research_visual_findings=research_visual_findings,
                source_figures=report_source_figures,
                coverage_review_status=artifact.get(
                    "coverage_review_status", "unreviewed"
                ),
                coverage_review_notes=[
                    item
                    for item in artifact.get("coverage_review_notes", [])
                    if isinstance(item, str) and item
                ][:8],
                diagrams=diagrams,
                equations=equations,
                charts=chapter.charts,
                timelines=[
                    domains.bd.distill.ai.schemas.ReportTimeline(
                        title=timeline.title,
                        accessible_description=timeline.accessible_description,
                        events=[
                            domains.bd.distill.ai.schemas.ReportTimelineEvent(
                                label=event.label,
                                description=event.description,
                                date_or_order=event.date_or_order,
                                attribution=attribution_for(
                                    event.attribution, event.learning_unit_ids
                                ),
                                learning_unit_ids=event.learning_unit_ids,
                                source_refs=source_refs(event.learning_unit_ids),
                            )
                            for event in timeline.events
                        ],
                    )
                    for timeline in chapter.timelines
                ],
                maps=maps,
            )
        )
        chapter_charts.extend(chapter.charts)

    covered_pages = sorted(
        {
            evidence["page_number"]
            for lesson in learning_units.values()
            for evidence in lesson["evidence"]
        }
    )
    uncovered_pages = sorted(
        {page["page_number"] for page in source_pages} - set(covered_pages)
    )
    review_notes = [
        "This is an automated draft. No representative human-reviewed evaluation set has been run for this book.",
        *(
            [
                (
                    "No source-cited decision brief was available for publication; "
                    "the Learning Guide contains the source-grounded synthesis."
                )
            ]
            if decision_brief is None and not decision_brief_error_type
            else []
        ),
        *(
            [
                f"Decision brief generation was unavailable ({decision_brief_error_type}); the source-grounded guide is complete."
            ]
            if decision_brief_error_type
            else []
        ),
        *[
            item
            for item in state.get("chapter_mapping_notes", [])
            if isinstance(item, str) and item
        ],
        *visual_review_notes,
        *citation_review_notes,
        *synthesis_review_notes,
        *coverage_review_notes,
    ]
    source_status = state.get("source_status")
    if isinstance(source_status, dict):
        review_notes.extend(
            f"External web research through {source} returned {status}; its findings may be incomplete."
            for source, status in source_status.items()
            if isinstance(source, str)
            and isinstance(status, str)
            and status not in {"complete", "not_requested"}
        )
    if research_context.error_type == "NoSearchQueriesExecuted":
        review_notes.append(
            "External research was enabled, but no Search MCP query was executed; the report uses the book as its evidence source."
        )
    elif research_context.error_type:
        review_notes.append(
            f"External research did not complete ({research_context.error_type}); any collected sources are retained, "
            "but its findings may be incomplete."
        )
    elif research_context.status in {"unavailable", "unsupported_provider"}:
        review_notes.append(
            f"External research was {research_context.status}; this report uses the book as its evidence source."
        )
    elif research_context.status == "no_results" and not research_context.sources:
        review_notes.append(
            "External research returned no sources; this report uses the book as its evidence source."
        )
    if invalid_decision_external_refs:
        review_notes.append(
            "The optional decision brief was omitted because it referenced unread or unknown external sources."
        )
    review_notes.append(
        f"Distill processed {state['selected_page_count']} of {state['expected_page_count']} physical pages "
        f"using content-selection revision {state['content_selection_revision']}. Excluded pages remain available in Ingestion."
    )
    for page in source_pages:
        if page.get("review_required"):
            review_notes.append(
                f"Page {page['page_number']} was marked for review during ingestion quality assurance."
            )
    for ref in unit_refs:
        artifact = json.loads(
            await storage.read_text(
                domains.bd.distill.ai.keys.learning_unit_key(
                    book_id, run_id, ref["unit_id"]
                ),
            )
        )
        review_notes.extend(artifact.get("review_flags", []))
        review_notes.extend(
            f"Page {ref['page_number']} omitted material during learning extraction: {omission}"
            for omission in artifact.get("omitted_material", [])
        )
    for page_number in uncovered_pages:
        review_notes.append(
            f"No verified learning unit cited page {page_number}; inspect this page for omitted material."
        )
    review_required = True
    report = domains.bd.distill.ai.schemas.StudyGuideDocument(
        title=f"{state.get('title') or 'Book'} — Learning Guide",
        book_id=book_id,
        extraction_run_id=state["extraction_run_id"],
        ingestion_ai_run_id=ingestion_ai_run_id,
        distill_run_id=run_id,
        source_page_count=state["expected_page_count"],
        selected_page_count=state["selected_page_count"],
        excluded_page_count=state["expected_page_count"] - state["selected_page_count"],
        content_selection_revision=state["content_selection_revision"],
        processed_page_count=state.get(
            "processed_page_count", state["selected_page_count"]
        ),
        processed_book_revision=state.get(
            "processed_book_revision", state["content_selection_revision"]
        ),
        generated_at=state["run_created_at"],
        central_thesis=book_synthesis.central_thesis,
        central_thesis_attribution=attribution_for(
            book_synthesis.central_thesis_attribution,
            book_synthesis.central_thesis_learning_unit_ids,
        ),
        central_thesis_source_refs=source_refs(
            book_synthesis.central_thesis_learning_unit_ids
        ),
        key_takeaways=[
            report_lesson(item.model_dump(mode="json"))
            for item in book_synthesis.key_takeaways
        ],
        cross_chapter_connections=[
            report_lesson(item.model_dump(mode="json"))
            for item in book_synthesis.cross_chapter_connections
        ],
        chapters=chapters,
        limitation_notes=[
            report_lesson(item.model_dump(mode="json"))
            for item in book_synthesis.limitations
        ],
        decision_brief=decision_brief,
        research_context=research_context,
        review_notes=sorted(set(review_notes)),
        charts=chapter_charts,
        covered_pages=covered_pages,
        uncovered_pages=uncovered_pages,
        review_required=review_required,
    )
    for page_number in domains.bd.distill.ai.domain.evidence_page_numbers(report):
        source_page = source_page_by_number.get(page_number)
        if source_page is None:
            continue
        page_text = await storage.read_text(source_page["source_key"])
        if (
            hashlib.sha256(page_text.encode("utf-8")).hexdigest()
            != source_page["source_sha256"]
        ):
            raise ValueError(
                f"normalized source page {page_number} failed its report integrity check"
            )
        source_text_by_page[page_number] = page_text
    structural_quality = domains.bd.distill.ai.domain.assess_report_structure(
        report,
        expected_page_count=state["expected_page_count"],
        expected_page_numbers=[page["page_number"] for page in source_pages],
        source_pages=source_pages,
        source_text_by_page=source_text_by_page,
    )
    if structural_quality.errors:
        raise ValueError(
            "Learning Guide failed deterministic citation or page-accounting checks: "
            + ", ".join(structural_quality.errors)
        )
    review_packet = {
        "report_title": report.title,
        "central_thesis": report.central_thesis,
        "key_takeaways": [
            {"title": item.title, "explanation": item.explanation[:500]}
            for item in report.key_takeaways[:8]
        ],
        "cross_chapter_connections": [
            {"title": item.title, "explanation": item.explanation[:500]}
            for item in report.cross_chapter_connections[:8]
        ],
        "chapters": [
            {
                "title": chapter.title,
                "overview": chapter.overview[:700],
                "lessons": [
                    {"title": item.title, "explanation": item.explanation[:350]}
                    for item in chapter.lessons[:6]
                ],
                "learning_objectives": [
                    {
                        "objective_id": item.objective_id,
                        "outcome": item.outcome,
                        "importance": item.importance,
                    }
                    for item in chapter.learning_objectives
                ],
                "practice_items": [
                    {
                        "practice_id": item.practice_id,
                        "question": item.question[:240],
                        "kind": item.kind,
                    }
                    for item in chapter.practice_items
                ],
                "open_questions": [item.title for item in chapter.open_questions[:4]],
                "visual_counts": {
                    "diagrams": len(chapter.diagrams),
                    "equations": len(chapter.equations),
                    "charts": len(chapter.charts),
                    "timelines": len(chapter.timelines),
                    "maps": len(chapter.maps),
                    "source_figures": len(chapter.source_figures),
                },
            }
            for chapter in report.chapters[:40]
        ],
        "decision_brief": report.decision_brief.model_dump(mode="json")
        if report.decision_brief
        else None,
        "limitation_notes": [item.title for item in report.limitation_notes[:8]],
        "existing_review_notes": report.review_notes[:24],
        "structural_quality": structural_quality.model_dump(mode="json"),
    }
    try:
        review = (
            await review_report(review_packet) if review_report is not None else None
        )
        if not isinstance(review, domains.bd.distill.ai.schemas.ReportReviewOutput):
            raise TypeError("report reviewer returned no valid ReportReviewOutput")
        reviewer_notes = [
            f"Editorial review ({item.severity}, {item.area}): {item.issue} Recommendation: {item.recommendation}"
            for item in review.findings
        ]
        report = report.model_copy(
            update={
                "review_notes": sorted({*report.review_notes, *reviewer_notes}),
                "review_required": report.review_required
                or any(finding.severity == "critical" for finding in review.findings),
            }
        )
    except Exception as error:  # noqa: BLE001 — editorial review never overrides deterministic publication checks.
        report = report.model_copy(
            update={
                "review_notes": sorted(
                    {
                        *report.review_notes,
                        f"Editorial review was unavailable ({type(error).__name__}); deterministic checks passed.",
                    }
                ),
            }
        )
    report_json = domains.bd.distill.ai.domain.json_body(report.model_dump(mode="json"))
    source_figure_data = (
        await domains.bd.distill.source.rendering.service.read_source_figure_data(
            report,
            book_id,
            storage,
        )
    )
    report_html = domains.bd.distill.source.rendering.domain.render_html(
        report, source_figure_data
    )
    report_key = domains.bd.distill.ai.keys.report_key(book_id, run_id)
    html_key = domains.bd.distill.ai.keys.html_key(book_id, run_id)
    await storage.write(
        report_key, report_json, content_type=domains.bd.distill.ai.params.JSON_TYPE
    )
    await storage.write(
        html_key,
        report_html,
        content_type=domains.bd.distill.source.rendering.params.HTML_TYPE,
    )
    return {
        "report_key": report_key,
        "html_key": html_key,
        "report_sha256": hashlib.sha256(report_json.encode("utf-8")).hexdigest(),
        "html_sha256": hashlib.sha256(report_html.encode("utf-8")).hexdigest(),
        "covered_page_count": len(covered_pages),
        "uncovered_pages": uncovered_pages,
        "review_required": report.review_required,
        "structural_quality": structural_quality.model_dump(mode="json"),
    }
