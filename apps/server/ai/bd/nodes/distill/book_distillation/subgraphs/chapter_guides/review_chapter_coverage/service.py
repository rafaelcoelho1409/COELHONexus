"""Run deterministic chapter coverage checks and review only flagged chapters."""
from __future__ import annotations
import domains
from ....... import agents, graphs

import asyncio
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


def _review_packet(
    chapter: domains.bd.distill.ai.entities.LogicalChapterRef,
    parts: list[dict[str, Any]],
    units: list[dict[str, Any]],
) -> dict[str, Any]:
    guide_parts = []
    selected_part_indexes = _spread_indexes(
        len(parts),
        domains.bd.distill.ai.params.COVERAGE_REVIEW_MAX_PARTS,
    )
    item_limit = domains.bd.distill.ai.params.COVERAGE_REVIEW_MAX_GUIDE_ITEMS
    per_part, remaining_parts = divmod(item_limit, max(1, len(selected_part_indexes)))
    for selected_index, part_index in enumerate(selected_part_indexes):
        part = parts[part_index]
        synthesis = domains.bd.distill.ai.schemas.ChapterSynthesis.model_validate(part["synthesis"])
        item_budget = per_part + (1 if selected_index < remaining_parts else 0)
        guide_items = [
            ("lessons", item)
            for item in synthesis.lessons
        ] + [
            ("open_questions", item)
            for item in synthesis.open_questions
        ]
        selected_items = guide_items[:item_budget]
        guide_parts.append({
            "overview": synthesis.overview[:900],
            "lessons": [
                {
                    "title": lesson.title,
                    "explanation": lesson.explanation[:450],
                    "learning_unit_ids": lesson.learning_unit_ids,
                }
                for kind, lesson in selected_items
                if kind == "lessons"
            ],
            "open_questions": [
                {
                    "title": question.title,
                    "explanation": question.explanation[:350],
                    "learning_unit_ids": question.learning_unit_ids,
                }
                for kind, question in selected_items
                if kind == "open_questions"
            ],
        })
    uncovered = set(chapter.get("uncovered_unit_ids", []))
    selected_units = [unit for unit in units if unit.get("learning_unit_id") in uncovered]
    if len(selected_units) < domains.bd.distill.ai.params.COVERAGE_REVIEW_MAX_UNITS:
        selected_ids = {unit.get("learning_unit_id") for unit in selected_units}
        selected_units.extend(
            unit for unit in units
            if unit.get("learning_unit_id") not in selected_ids
        )
    selected_units = selected_units[:domains.bd.distill.ai.params.COVERAGE_REVIEW_MAX_UNITS]
    return {
        "section": {
            "title": chapter["title"],
            "section_path": chapter["section_path"],
            "first_page": chapter["first_page"],
            "last_page": chapter["last_page"],
        },
        "deterministic_findings": chapter.get("review_flags", [])[:24],
        "verified_learning_units": [
            {
                "learning_unit_id": unit.get("learning_unit_id"),
                "kind": unit.get("kind"),
                "title": unit.get("title"),
                "claim": str(unit.get("claim", ""))[:500],
                "explanation": str(unit.get("explanation", ""))[:500],
                "evidence": [
                    {"page_number": item.get("page_number"), "quote": str(item.get("quote", ""))[:240]}
                    for item in unit.get("evidence", [])[:1]
                ],
            }
            for unit in selected_units
        ],
        "chapter_guide": {
            "parts": guide_parts,
        },
    }


async def _review_one(
    dependencies: graphs.distill.book_distillation.entities.DistillDependencies,
    state: dict[str, Any],
    chapter: domains.bd.distill.ai.entities.LogicalChapterRef,
) -> domains.bd.distill.ai.entities.LogicalChapterRef:
    storage = dependencies.storage
    parts = []
    for ref in chapter["chapter_refs"]:
        artifact = json.loads(await storage.read_text(ref["artifact_key"]))
        if artifact.get("unit_ids") != ref["unit_ids"]:
            raise ValueError(f"chapter part {ref['chapter_id']!r} has conflicting learning-unit IDs")
        parts.append(artifact)
    unit_sources = [
        source
        for ref in chapter["chapter_refs"]
        for source in ref.get("unit_sources", [])
    ]
    packet = None
    if chapter.get("review_flags"):
        units = await domains.bd.distill.ai.synthesize.service.read_learning_units(
            storage,
            state["book_id"],
            state["run_id"],
            chapter["unit_ids"],
            unit_sources,
        )
        packet = _review_packet(chapter, parts, units)
    packet_sha256 = hashlib.sha256(
        json.dumps(packet or {}, ensure_ascii = False, sort_keys = True, separators = (",", ":")).encode("utf-8"),
    ).hexdigest()
    saved_statuses = {part.get("coverage_review_status") for part in parts}
    saved_hashes = {part.get("coverage_review_input_sha256") for part in parts}
    if (
        packet is not None
        and len(saved_statuses) == 1
        and next(iter(saved_statuses)) in {"assistant_reviewed", "review_required", "unavailable"}
        and saved_hashes == {packet_sha256}
    ):
        return chapter

    review_status = "deterministic_passed"
    review_notes: list[str] = []
    if packet is not None:
        try:
            await graphs.service.report_node_activity(
                dependencies.progress_callback,
                "review_chapter_coverage",
                f"Reviewing flagged chapter · {chapter['title'][:100]}",
            )
            review = await agents.distill.report_reviewer.service.review_packet(
                dependencies.report_reviewer,
                packet,
                run_id = state["run_id"],
                context_kind = "chapter",
            )
            findings = [
                item for item in review.findings
                if item.area in domains.bd.distill.ai.params.COVERAGE_REVIEW_AREAS
            ]
            actionable = [item for item in findings if item.severity in {"warning", "critical"}]
            review_status = "review_required" if actionable else "assistant_reviewed"
            review_notes.extend(
                f"{item.severity}: {item.issue[:350]} Recommendation: {item.recommendation[:350]}"
                for item in (actionable or findings)[:6]
            )
            if actionable:
                review_notes.append("The flagged chapter needs human review; automated corrections were skipped.")
        except Exception as error:  # noqa: BLE001 — editorial review does not block grounded publication.
            review_status = "unavailable"
            review_notes.append(f"Chapter coverage review was unavailable ({type(error).__name__}).")
            logger.warning(
                "[bd-distill] selective chapter review unavailable chapter=%s error_type=%s",
                chapter["chapter_id"],
                type(error).__name__,
            )

    for ref, artifact in zip(chapter["chapter_refs"], parts, strict = True):
        artifact.update({
            "coverage_review_status": review_status,
            "coverage_review_notes": list(dict.fromkeys(review_notes))[:8],
            "coverage_review_input_sha256": packet_sha256,
        })
        await storage.write(
            ref["artifact_key"],
            domains.bd.distill.ai.domain.json_body(artifact),
            content_type = domains.bd.distill.ai.params.JSON_TYPE,
        )
    return chapter


async def review_chapter_coverage(
    dependencies: graphs.distill.book_distillation.entities.DistillDependencies,
    state: dict[str, Any],
) -> dict[str, Any]:
    """Review only chapters with deterministic coverage, citation, or synthesis flags."""
    chapters = sorted(
        state.get("logical_chapters", []),
        key = lambda ref: (ref["first_page"], ref["chapter_id"]),
    )
    if not chapters:
        raise ValueError("chapter merge produced no logical chapters to review")
    semaphore = asyncio.Semaphore(domains.bd.distill.ai.params.COVERAGE_REVIEW_CONCURRENCY)

    async def review_one(chapter: domains.bd.distill.ai.entities.LogicalChapterRef):
        async with semaphore:
            return await _review_one(dependencies, state, chapter)

    reviewed = await asyncio.gather(*(review_one(chapter) for chapter in chapters))
    return {"reviewed_chapters": reviewed}
