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
    """Require every prepared group and synthesis part before forming report chapters."""
    chapter_groups = state.get("chapter_group_refs", [])
    planned_group_ids = [ref.get("structure_id") for ref in chapter_groups]
    if any(
        not isinstance(group_id, str) or not group_id for group_id in planned_group_ids
    ) or len(planned_group_ids) != len(set(planned_group_ids)):
        raise ValueError(
            "the prepared chapter groups contain a missing or duplicate identity"
        )

    planned_parts = {}
    for chapter_group in chapter_groups:
        for part in chapter_group.get("chapter_refs", []):
            chapter_id = part.get("chapter_id")
            if (
                not isinstance(chapter_id, str)
                or not chapter_id
                or chapter_id in planned_parts
            ):
                raise ValueError(
                    "the prepared chapter groups contain a missing or duplicate synthesis part ID"
                )
            planned_parts[chapter_id] = part
    synthesized_parts = {}
    for ref in state.get("synthesized_chapters", []):
        chapter_id = ref.get("chapter_id")
        if (
            not isinstance(chapter_id, str)
            or not chapter_id
            or chapter_id in synthesized_parts
        ):
            raise ValueError(
                "chapter synthesis results contain a missing or duplicate part ID"
            )
        synthesized_parts[chapter_id] = ref
    if set(synthesized_parts) != set(planned_parts):
        missing = set(planned_parts) - set(synthesized_parts)
        unexpected = set(synthesized_parts) - set(planned_parts)
        raise ValueError(
            "chapter synthesis did not complete its plan "
            f"(missing={len(missing)}, unexpected={len(unexpected)})",
        )

    logical_chapters: list[domains.bd.distill.ai.entities.LogicalChapterRef] = []
    for chapter_group in sorted(
        chapter_groups,
        key=lambda ref: (ref["first_page"], ref["last_page"], ref["structure_id"]),
    ):
        group_id = chapter_group["structure_id"]
        chapter_refs = sorted(
            chapter_group.get("chapter_refs", []),
            key=lambda ref: (ref["part_index"], ref["chapter_id"]),
        )

        unit_ids: list[str] = []
        uncovered_unit_ids: list[str] = []
        review_flags: list[str] = []
        repair_flags: list[str] = []
        part_artifacts: list[
            tuple[
                dict[str, Any],
                dict[str, Any],
                domains.bd.distill.ai.schemas.ChapterSynthesis,
            ]
        ] = []
        for chapter_ref in chapter_refs:
            artifact_key = chapter_ref["artifact_key"]
            if not await dependencies.storage.exists(artifact_key):
                raise ValueError(
                    f"chapter synthesis artifact {chapter_ref['chapter_id']!r} is missing"
                )
            artifact = json.loads(await dependencies.storage.read_text(artifact_key))
            if artifact.get("unit_ids") != chapter_ref["unit_ids"]:
                raise ValueError(
                    f"chapter synthesis artifact {chapter_ref['chapter_id']!r} has conflicting source units",
                )
            chapter_input = json.loads(
                await dependencies.storage.read_text(chapter_ref["input_key"])
            )
            if (
                chapter_input.get("structure_id") != chapter_group.get("structure_id")
                or chapter_input.get("part_index") != chapter_ref["part_index"]
            ):
                raise ValueError(
                    f"chapter input {chapter_ref['chapter_id']!r} does not match its chapter plan"
                )
            synthesis = domains.bd.distill.ai.schemas.ChapterSynthesis.model_validate(
                artifact["synthesis"]
            )
            part_artifacts.append((chapter_ref, artifact, synthesis))
            unit_ids.extend(chapter_ref["unit_ids"])

        missing_ids = {
            unit_id
            for chapter_ref, _artifact, synthesis in part_artifacts
            for unit_id in set(chapter_ref["unit_ids"])
            - domains.bd.distill.ai.synthesize.domain.chapter_required_text_ids(
                synthesis
            )
        }
        if missing_ids:
            unit_sources = [
                source
                for chapter_ref in chapter_refs
                for source in chapter_ref.get("unit_sources", [])
            ]
            missing_units = (
                await domains.bd.distill.ai.synthesize.service.read_learning_units(
                    dependencies.storage,
                    state["book_id"],
                    state["run_id"],
                    sorted(missing_ids),
                    unit_sources,
                )
            )
            units_by_id = {unit["learning_unit_id"]: unit for unit in missing_units}
            repaired_ids: list[str] = []
            for part_index, (chapter_ref, artifact, synthesis) in enumerate(
                part_artifacts
            ):
                part_missing_ids = set(chapter_ref["unit_ids"]) - (
                    domains.bd.distill.ai.synthesize.domain.chapter_required_text_ids(
                        synthesis
                    )
                )
                verified_missing = [
                    units_by_id[unit_id]
                    for unit_id in chapter_ref["unit_ids"]
                    if unit_id in part_missing_ids
                    and unit_id in units_by_id
                    and units_by_id[unit_id].get("verification_status") == "verified"
                ]
                if not verified_missing:
                    continue
                fallback = (
                    domains.bd.distill.ai.synthesize.domain.fallback_chapter_synthesis(
                        verified_missing
                    )
                )
                if len(synthesis.lessons) + len(fallback.lessons) > 24:
                    continue
                synthesis = synthesis.model_copy(
                    update={
                        "lessons": [*synthesis.lessons, *fallback.lessons],
                    }
                )
                part_artifacts[part_index] = (chapter_ref, artifact, synthesis)
                artifact["synthesis"] = synthesis.model_dump(mode="json")
                repaired_unit_ids = [
                    unit["learning_unit_id"] for unit in verified_missing
                ]
                repaired_ids.extend(repaired_unit_ids)
                previous_repairs = artifact.get("coverage_auto_repairs", [])
                if not isinstance(previous_repairs, list):
                    previous_repairs = []
                artifact["coverage_auto_repairs"] = list(
                    dict.fromkeys(
                        [
                            *(
                                item
                                for item in previous_repairs
                                if isinstance(item, str) and item
                            ),
                            "Added source-verified lesson text for uncovered learning units: "
                            + ", ".join(repaired_unit_ids),
                        ]
                    )
                )
                await dependencies.storage.write(
                    chapter_ref["artifact_key"],
                    domains.bd.distill.ai.domain.json_body(artifact),
                    content_type=domains.bd.distill.ai.params.JSON_TYPE,
                )
            if repaired_ids:
                repair_flags.append(
                    f"Automatically restored source-verified lesson coverage for "
                    f"{len(set(repaired_ids))} learning unit(s)."
                )

        for chapter_ref, artifact, synthesis in part_artifacts:
            uncovered_ids = set(
                chapter_ref["unit_ids"]
            ) - domains.bd.distill.ai.synthesize.domain.chapter_required_text_ids(
                synthesis,
            )
            if uncovered_ids:
                uncovered_unit_ids.extend(sorted(uncovered_ids))
                review_flags.append(
                    f"{len(uncovered_ids)} source learning unit(s) are not cited by the chapter guide."
                )
            for field in ("citation_review_flags", "synthesis_review_flags"):
                review_flags.extend(
                    str(flag)
                    for flag in artifact.get(field, [])
                    if isinstance(flag, str) and flag
                )
            repair_flags.extend(
                str(flag)
                for flag in artifact.get("coverage_auto_repairs", [])
                if isinstance(flag, str) and flag
            )

        expected_part_count = len(chapter_refs)
        if any(
            ref.get("part_count", expected_part_count) != expected_part_count
            for ref in chapter_refs
        ):
            raise ValueError(
                f"chapter group {group_id!r} has an inconsistent synthesis part count"
            )

        logical_chapters.append(
            {
                "chapter_id": group_id,
                "structure_id": group_id,
                "title": chapter_group["title"],
                "section_path": chapter_group["section_path"],
                "first_page": chapter_group["first_page"],
                "last_page": chapter_group["last_page"],
                **{
                    key: chapter_group[key]
                    for key in ("source_entry_id", "parent_entry_id", "chapter_order")
                    if key in chapter_group and chapter_group[key] is not None
                },
                "unit_ids": list(dict.fromkeys(unit_ids)),
                "chapter_refs": chapter_refs,
                "review_flags": list(dict.fromkeys(review_flags)),
                "uncovered_unit_ids": list(dict.fromkeys(uncovered_unit_ids)),
                "coverage_auto_repairs": list(dict.fromkeys(repair_flags)),
            }
        )

    return {"logical_chapters": logical_chapters}
