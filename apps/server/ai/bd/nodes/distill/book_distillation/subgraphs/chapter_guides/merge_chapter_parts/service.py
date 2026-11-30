"""Validate chapter fan-out completeness and assemble logical chapter references."""
from __future__ import annotations
import domains
from ....... import graphs

import json
from typing import Any


async def merge_chapter_parts(
    dependencies: graphs.distill.book_distillation.entities.DistillDependencies,
    state: dict[str, Any],
) -> dict[str, Any]:
    """Require every planned retrieval and synthesis part before forming report chapters."""
    retrieval_refs = state.get("chapter_retrieval_refs", [])
    retrieval_results = {
        ref["retrieval_id"]: ref
        for ref in state.get("chapter_retrieval_results", [])
    }
    planned_retrieval_ids = {ref["retrieval_id"] for ref in retrieval_refs}
    if set(retrieval_results) != planned_retrieval_ids:
        raise ValueError("chapter retrieval results do not match the prepared chapter plan")

    planned_parts = {
        part["chapter_id"]: part
        for retrieval_ref in retrieval_refs
        for part in retrieval_ref.get("chapter_refs", [])
    }
    synthesized_parts = {
        ref["chapter_id"]: ref
        for ref in state.get("synthesized_chapters", [])
    }
    if set(synthesized_parts) != set(planned_parts):
        missing = set(planned_parts) - set(synthesized_parts)
        unexpected = set(synthesized_parts) - set(planned_parts)
        raise ValueError(
            "chapter synthesis did not complete its plan "
            f"(missing={len(missing)}, unexpected={len(unexpected)})",
        )

    logical_chapters: list[domains.bd.distill.ai.entities.LogicalChapterRef] = []
    for retrieval_ref in sorted(
        retrieval_refs,
        key = lambda ref: (ref["first_page"], ref["last_page"], ref["retrieval_id"]),
    ):
        retrieval_id = retrieval_ref["retrieval_id"]
        retrieval_result = retrieval_results[retrieval_id]
        chapter_refs = sorted(
            retrieval_ref.get("chapter_refs", []),
            key = lambda ref: (ref["part_index"], ref["chapter_id"]),
        )
        expected_ids = {ref["chapter_id"] for ref in chapter_refs}
        if set(retrieval_result.get("chapter_ids", [])) != expected_ids:
            raise ValueError(f"chapter retrieval {retrieval_id!r} is missing planned parts")

        unit_ids: list[str] = []
        uncovered_unit_ids: list[str] = []
        review_flags: list[str] = []
        for chapter_ref in chapter_refs:
            artifact_key = chapter_ref["artifact_key"]
            if not await dependencies.storage.exists(artifact_key):
                raise ValueError(f"chapter synthesis artifact {chapter_ref['chapter_id']!r} is missing")
            artifact = json.loads(await dependencies.storage.read_text(artifact_key))
            if artifact.get("unit_ids") != chapter_ref["unit_ids"]:
                raise ValueError(
                    f"chapter synthesis artifact {chapter_ref['chapter_id']!r} has conflicting source units",
                )
            chapter_input = json.loads(await dependencies.storage.read_text(chapter_ref["input_key"]))
            if (
                chapter_input.get("structure_id") != retrieval_ref.get("structure_id")
                or chapter_input.get("part_index") != chapter_ref["part_index"]
            ):
                raise ValueError(f"chapter input {chapter_ref['chapter_id']!r} does not match its chapter plan")
            synthesis = domains.bd.distill.ai.schemas.ChapterSynthesis.model_validate(artifact["synthesis"])
            uncovered_ids = set(chapter_ref["unit_ids"]) - domains.bd.distill.ai.synthesize.domain.chapter_required_text_ids(
                synthesis,
            )
            if uncovered_ids:
                uncovered_unit_ids.extend(sorted(uncovered_ids))
                review_flags.append(
                    f"{len(uncovered_ids)} source learning unit(s) are not cited by the chapter guide."
                )
            for field in ("citation_review_flags", "synthesis_review_flags"):
                review_flags.extend(
                    str(flag) for flag in artifact.get(field, []) if isinstance(flag, str) and flag
                )
            unit_ids.extend(chapter_ref["unit_ids"])

        expected_part_count = len(chapter_refs)
        if any(ref.get("part_count", expected_part_count) != expected_part_count for ref in chapter_refs):
            raise ValueError(f"chapter {retrieval_id!r} has an inconsistent synthesis part count")

        logical_chapters.append({
            "chapter_id": retrieval_ref.get("structure_id", retrieval_id),
            "retrieval_id": retrieval_id,
            "structure_id": retrieval_ref.get("structure_id", retrieval_id),
            "title": retrieval_ref["title"],
            "section_path": retrieval_ref["section_path"],
            "first_page": retrieval_ref["first_page"],
            "last_page": retrieval_ref["last_page"],
            "unit_ids": list(dict.fromkeys(unit_ids)),
            "chapter_refs": chapter_refs,
            "review_flags": list(dict.fromkeys(review_flags)),
            "uncovered_unit_ids": list(dict.fromkeys(uncovered_unit_ids)),
        })

    return {"logical_chapters": logical_chapters}
