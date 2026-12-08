"""Prepare chapter groups and load persisted learning-unit evidence."""

from __future__ import annotations
import domains

import json
from collections.abc import Awaitable, Callable
from typing import Any


async def read_learning_units(
    storage: Any,
    book_id: str,
    run_id: str,
    unit_ids: list[str],
    unit_sources: list[dict[str, str]] | None = None,
) -> list[dict[str, Any]]:
    """Resolve lesson IDs through their persisted source-chunk artifacts.

    Older chapter checkpoints only carry lesson IDs, so unresolved IDs are
    recovered by scanning the run's immutable source-chunk artifacts once.
    """
    requested_ids = list(dict.fromkeys(unit_ids))
    wanted = set(requested_ids)
    records_by_id: dict[str, dict[str, Any]] = {}
    source_by_lesson = {
        item["learning_unit_id"]: item["source_unit_id"]
        for item in unit_sources or []
        if isinstance(item, dict)
        and isinstance(item.get("learning_unit_id"), str)
        and isinstance(item.get("source_unit_id"), str)
        and item["learning_unit_id"] in wanted
    }
    loaded_source_keys: set[str] = set()

    async def load_source_artifact(key: str) -> None:
        artifact = json.loads(await storage.read_text(key))
        for lesson in artifact.get("lessons", []):
            lesson_id = (
                lesson.get("learning_unit_id") if isinstance(lesson, dict) else None
            )
            if lesson_id in wanted:
                records_by_id[lesson_id] = {
                    **lesson,
                    "source_page_number": artifact.get("page_number"),
                    "section_path": artifact.get("section_path", []),
                }

    for source_unit_id in dict.fromkeys(source_by_lesson.values()):
        source_key = domains.bd.distill.ai.keys.learning_unit_key(
            book_id, run_id, source_unit_id
        )
        loaded_source_keys.add(source_key)
        await load_source_artifact(source_key)

    missing_ids = wanted - records_by_id.keys()
    if missing_ids:
        prefix = (
            f"{domains.bd.distill.ai.keys.run_prefix(book_id, run_id)}learning-units/"
        )
        for key in await storage.list(prefix):
            if key in loaded_source_keys:
                continue
            await load_source_artifact(key)
            missing_ids = wanted - records_by_id.keys()
            if not missing_ids:
                break

    if missing_ids:
        missing = ", ".join(sorted(missing_ids)[:5])
        raise ValueError(
            f"chapter learning units have no persisted source artifact: {missing}"
        )
    return [records_by_id[unit_id] for unit_id in requested_ids]


async def _write_chapter_input(
    storage: Any,
    book_id: str,
    run_id: str,
    title: str,
    section_path: tuple[str, ...],
    source_entry_id: str | None,
    parent_entry_id: str | None,
    chapter_order: int,
    first_page: int,
    last_page: int,
    subsection_paths: list[list[str]],
    batch: int,
    unit_ids: list[str],
    unit_sources: list[dict[str, str]],
    source_figures: list[dict[str, Any]],
) -> dict[str, Any]:
    structure_id = domains.bd.distill.ai.domain.chapter_structure_id(
        title,
        section_path,
        first_page,
        last_page,
        source_entry_id=source_entry_id,
        chapter_order=chapter_order,
    )
    chapter_id = domains.bd.distill.ai.domain.stable_id(
        structure_id, str(batch), *unit_ids
    )
    input_key = domains.bd.distill.ai.keys.chapter_input_key(
        book_id, run_id, chapter_id
    )
    record = {
        "chapter_id": chapter_id,
        "structure_id": structure_id,
        "source_entry_id": source_entry_id,
        "parent_entry_id": parent_entry_id,
        "chapter_order": chapter_order,
        "section_path": list(section_path),
        "first_page": first_page,
        "last_page": last_page,
        "subsection_paths": subsection_paths,
        "part_index": batch,
        "title": title if batch == 0 else f"{title} — Part {batch + 1}",
        "unit_ids": list(unit_ids),
        "unit_sources": unit_sources,
        "source_figures": source_figures,
    }
    if await storage.exists(input_key):
        existing = json.loads(await storage.read_text(input_key))
        legacy_record = {
            key: value
            for key, value in record.items()
            if key not in {"unit_sources", "source_figures"}
        }
        legacy_record_with_units = {
            key: value for key, value in record.items() if key != "source_figures"
        }
        if existing not in (record, legacy_record, legacy_record_with_units):
            raise ValueError(
                "an immutable chapter-input key has conflicting learning units"
            )
    else:
        await storage.write(
            input_key,
            domains.bd.distill.ai.domain.json_body(record),
            content_type=domains.bd.distill.ai.params.JSON_TYPE,
        )
    return {
        "chapter_id": chapter_id,
        "artifact_key": domains.bd.distill.ai.keys.chapter_key(
            book_id, run_id, chapter_id
        ),
        "section_path": list(section_path),
        "part_index": batch,
        "structure_id": structure_id,
        "source_entry_id": source_entry_id,
        "parent_entry_id": parent_entry_id,
        "chapter_order": chapter_order,
        "title": title,
        "first_page": first_page,
        "last_page": last_page,
        "unit_ids": list(unit_ids),
        "unit_sources": unit_sources,
        "input_key": input_key,
    }


async def prepare_chapters(
    storage: Any,
    state: dict[str, Any],
    on_unit_progress: Callable[[str, str, int], Awaitable[None]] | None = None,
) -> dict[str, Any]:
    refs = []
    completed_units = state.get("completed_units", [])
    total_units = len(completed_units)
    for ref in completed_units:
        if on_unit_progress is not None:
            await on_unit_progress(ref["unit_id"], "running", total_units)
        artifact_key = domains.bd.distill.ai.keys.learning_unit_key(
            state["book_id"], state["run_id"], ref["unit_id"]
        )
        artifact = json.loads(await storage.read_text(artifact_key))
        unit_ids = [item["learning_unit_id"] for item in artifact.get("lessons", [])]
        if unit_ids:
            refs.append({**ref, "learning_unit_ids": unit_ids})
        if on_unit_progress is not None:
            await on_unit_progress(ref["unit_id"], "done", total_units)
    refs.sort(key=lambda ref: (ref["page_number"], ref["char_start"], ref["unit_id"]))
    source_chapters = state.get("source_chapters", [])
    groups: list[dict[str, Any]] = []
    chapter_mapping_notes = list(state.get("chapter_mapping_notes", []))
    assigned_unit_ids: set[str] = set()
    if isinstance(source_chapters, list):
        valid_source_chapters = []
        for index, item in enumerate(source_chapters):
            if not isinstance(item, dict):
                continue
            title = item.get("title")
            first_page = item.get("first_page")
            last_page = item.get("last_page")
            if (
                not isinstance(title, str)
                or not title.strip()
                or type(first_page) is not int
                or type(last_page) is not int
                or first_page < 1
                or last_page < first_page
            ):
                continue
            section_path = item.get("section_path")
            if isinstance(section_path, list) and all(
                isinstance(part, str) for part in section_path
            ):
                section_path = [part.strip() for part in section_path if part.strip()]
            else:
                section_path = []
            if not section_path:
                section_path = [title.strip()]
            source_entry_id = item.get("source_entry_id")
            if not isinstance(source_entry_id, str) or not source_entry_id:
                source_entry_id = None
            parent_entry_id = item.get("parent_entry_id")
            if not isinstance(parent_entry_id, str) or not parent_entry_id:
                parent_entry_id = None
            chapter_order = item.get("chapter_order")
            if type(chapter_order) is not int:
                chapter_order = index
            start_char = item.get("start_char")
            if type(start_char) is not int or start_char < 0:
                start_char = None
            end_char = item.get("end_char")
            if (
                type(end_char) is not int
                or end_char < 0
                or (
                    first_page == last_page
                    and start_char is not None
                    and end_char <= start_char
                )
            ):
                end_char = None
            valid_source_chapters.append(
                {
                    **item,
                    "title": title.strip(),
                    "first_page": first_page,
                    "last_page": last_page,
                    "section_path": section_path,
                    "source_entry_id": source_entry_id,
                    "parent_entry_id": parent_entry_id,
                    "chapter_order": chapter_order,
                    "start_char": start_char,
                    "end_char": end_char,
                }
            )

        # Structure extraction can split one continuous heading into adjacent
        # spans with different entry IDs. Merge touching spans by their full
        # heading path, while keeping repeated headings with a page gap distinct.
        coalesced_by_heading: dict[tuple[str, ...], list[dict[str, Any]]] = {}
        for chapter in sorted(
            valid_source_chapters,
            key=lambda item: (
                item["first_page"],
                item["start_char"] if item["start_char"] is not None else -1,
                item["chapter_order"],
                item["source_entry_id"] or item["title"].casefold(),
            ),
        ):
            heading_key = (
                chapter["title"].casefold(),
                *(part.casefold() for part in chapter["section_path"]),
            )
            same_heading_groups = coalesced_by_heading.setdefault(heading_key, [])
            previous = same_heading_groups[-1] if same_heading_groups else None
            ranges_touch = (
                previous is not None
                and chapter["first_page"] <= previous["last_page"] + 1
            )
            if ranges_touch:
                if chapter["first_page"] == previous["first_page"]:
                    starts = [
                        value
                        for value in (previous["start_char"], chapter["start_char"])
                        if value is not None
                    ]
                    previous["start_char"] = min(starts) if starts else None
                previous["first_page"] = min(
                    previous["first_page"], chapter["first_page"]
                )
                if chapter["last_page"] >= previous["last_page"]:
                    previous["end_char"] = chapter["end_char"]
                previous["last_page"] = max(previous["last_page"], chapter["last_page"])
            else:
                same_heading_groups.append(dict(chapter))

        coalesced_source_chapters = [
            chapter
            for heading_groups in coalesced_by_heading.values()
            for chapter in heading_groups
        ]

        # When several contents headings share a page and OCR could not locate
        # separate text boundaries, synthesize their page as one explicit
        # grouped chapter. This retains all evidence without pretending the
        # headings have reliable individual spans.
        chapters_by_boundary_group: dict[str, list[dict[str, Any]]] = {}
        for chapter in coalesced_source_chapters:
            boundary_group_id = chapter.get("boundary_group_id")
            if isinstance(boundary_group_id, str) and boundary_group_id:
                chapters_by_boundary_group.setdefault(boundary_group_id, []).append(
                    chapter
                )

        grouped_boundary_ids = set(chapters_by_boundary_group)
        planned_source_chapters = [
            chapter
            for chapter in coalesced_source_chapters
            if chapter.get("boundary_group_id") not in grouped_boundary_ids
        ]
        for boundary_group_id, boundary_chapters in chapters_by_boundary_group.items():
            boundary_chapters.sort(
                key=lambda item: (item["chapter_order"], item["title"].casefold())
            )
            titles = list(dict.fromkeys(item["title"] for item in boundary_chapters))
            combined_title = " / ".join(titles)
            common_path = []
            for path_parts in zip(
                *(item["section_path"] for item in boundary_chapters), strict=False
            ):
                if len({part.casefold() for part in path_parts}) != 1:
                    break
                common_path.append(path_parts[0])
            title_keys = {title.casefold() for title in titles}
            while common_path and common_path[-1].casefold() in title_keys:
                common_path.pop()
            common_parent_ids = {item["parent_entry_id"] for item in boundary_chapters}
            planned_source_chapters.append(
                {
                    "title": combined_title,
                    "section_path": [*common_path, combined_title],
                    "first_page": min(item["first_page"] for item in boundary_chapters),
                    "last_page": max(item["last_page"] for item in boundary_chapters),
                    "source_entry_id": boundary_group_id,
                    "parent_entry_id": next(iter(common_parent_ids))
                    if len(common_parent_ids) == 1
                    else None,
                    "chapter_order": min(
                        item["chapter_order"] for item in boundary_chapters
                    ),
                    "start_char": None,
                    "end_char": None,
                }
            )

        planned_source_chapters.sort(
            key=lambda item: (
                item["first_page"],
                item["start_char"] if item["start_char"] is not None else -1,
                item["chapter_order"],
                item["source_entry_id"] or item["title"].casefold(),
            )
        )
        for index, chapter in enumerate(planned_source_chapters[:-1]):
            next_chapter = planned_source_chapters[index + 1]
            if (
                chapter["first_page"]
                <= next_chapter["first_page"]
                <= chapter["last_page"]
                and next_chapter["first_page"] == chapter["last_page"]
                and chapter["start_char"] is not None
                and next_chapter["start_char"] is not None
                and next_chapter["start_char"] > chapter["start_char"]
            ):
                chapter["end_char"] = next_chapter["start_char"]

        for chapter in planned_source_chapters:
            title = chapter.get("title")
            first_page = chapter.get("first_page")
            last_page = chapter.get("last_page")
            selected_refs = [
                ref
                for ref in refs
                if (
                    first_page <= ref["page_number"] <= last_page
                    and ref["unit_id"] not in assigned_unit_ids
                    and not (
                        ref["page_number"] == first_page
                        and chapter["start_char"] is not None
                        and ref["char_end"] <= chapter["start_char"]
                    )
                    and not (
                        ref["page_number"] == last_page
                        and chapter["end_char"] is not None
                        and ref["char_start"] >= chapter["end_char"]
                    )
                )
            ]
            if not selected_refs:
                chapter_mapping_notes.append(
                    f"Source section '{title}' on pages {first_page}–{last_page} had no supported extracted "
                    "lessons and is omitted from the synthesized chapters."
                )
                continue
            groups.append(
                {
                    "title": title,
                    "first_page": first_page,
                    "last_page": last_page,
                    "section_path": chapter["section_path"],
                    "source_entry_id": chapter["source_entry_id"],
                    "parent_entry_id": chapter["parent_entry_id"],
                    "chapter_order": chapter["chapter_order"],
                    "refs": selected_refs,
                }
            )
            assigned_unit_ids.update(ref["unit_id"] for ref in selected_refs)

    unassigned_by_root: dict[str, list[dict[str, Any]]] = {}
    for ref in refs:
        if ref["unit_id"] in assigned_unit_ids:
            continue
        path = [item.strip() for item in ref.get("section_path", []) if item.strip()]
        title = path[0] if path else "Unassigned material"
        unassigned_by_root.setdefault(title, []).append(ref)
    for chapter_order, (title, section_refs) in enumerate(
        sorted(
            unassigned_by_root.items(),
            key=lambda item: min(ref["page_number"] for ref in item[1]),
        ),
        start=len(groups),
    ):
        groups.append(
            {
                "title": title,
                "first_page": min(ref["page_number"] for ref in section_refs),
                "last_page": max(ref["page_number"] for ref in section_refs),
                "section_path": [title],
                "source_entry_id": None,
                "parent_entry_id": None,
                "chapter_order": chapter_order,
                "refs": section_refs,
            }
        )

    planned_groups = sorted(
        groups,
        key=lambda item: (
            item["first_page"],
            item["last_page"],
            item.get("chapter_order", 0),
            item["title"].casefold(),
        ),
    )
    structure_ids = [
        domains.bd.distill.ai.domain.chapter_structure_id(
            group["title"],
            group["section_path"],
            group["first_page"],
            group["last_page"],
            source_entry_id=group.get("source_entry_id"),
            chapter_order=group.get("chapter_order"),
        )
        for group in planned_groups
    ]
    if len(structure_ids) != len(set(structure_ids)):
        raise ValueError(
            "the prepared source chapters contain duplicate structural identities"
        )

    chapter_refs = []
    chapter_group_refs = []
    for group, structure_id in zip(planned_groups, structure_ids, strict=True):
        title = group["title"]
        section_path = tuple(group["section_path"])
        section_refs = group["refs"]
        source_figures = [
            {"figure_name": figure_name, "page_number": page["page_number"]}
            for page in state.get("source_pages", [])
            if group["first_page"] <= page.get("page_number", 0) <= group["last_page"]
            for figure_name in page.get("figures", [])
            if isinstance(figure_name, str) and figure_name
        ][:12]
        selected: list[str] = []
        selected_refs_by_unit: dict[str, dict[str, Any]] = {}
        group_chapter_refs = []
        batch_index = 0
        for ref in section_refs:
            for unit_id in ref.get("learning_unit_ids", []):
                selected.append(unit_id)
                selected_refs_by_unit[unit_id] = ref
                if (
                    len(selected)
                    == domains.bd.distill.ai.params.MAX_CHAPTER_UNITS_PER_REQUEST
                ):
                    subsection_paths = (
                        domains.bd.distill.ai.synthesize.domain.subsection_paths(
                            selected, selected_refs_by_unit
                        )
                    )
                    chapter_ref = await _write_chapter_input(
                        storage,
                        state["book_id"],
                        state["run_id"],
                        title,
                        section_path,
                        group.get("source_entry_id"),
                        group.get("parent_entry_id"),
                        group["chapter_order"],
                        group["first_page"],
                        group["last_page"],
                        subsection_paths,
                        batch_index,
                        selected,
                        [
                            {
                                "learning_unit_id": unit_id,
                                "source_unit_id": selected_refs_by_unit[unit_id][
                                    "unit_id"
                                ],
                            }
                            for unit_id in selected
                        ],
                        source_figures,
                    )
                    chapter_refs.append(chapter_ref)
                    group_chapter_refs.append(chapter_ref)
                    selected = []
                    selected_refs_by_unit = {}
                    batch_index += 1
        if selected:
            subsection_paths = domains.bd.distill.ai.synthesize.domain.subsection_paths(
                selected, selected_refs_by_unit
            )
            chapter_ref = await _write_chapter_input(
                storage,
                state["book_id"],
                state["run_id"],
                title,
                section_path,
                group.get("source_entry_id"),
                group.get("parent_entry_id"),
                group["chapter_order"],
                group["first_page"],
                group["last_page"],
                subsection_paths,
                batch_index,
                selected,
                [
                    {
                        "learning_unit_id": unit_id,
                        "source_unit_id": selected_refs_by_unit[unit_id]["unit_id"],
                    }
                    for unit_id in selected
                ],
                source_figures,
            )
            chapter_refs.append(chapter_ref)
            group_chapter_refs.append(chapter_ref)
        if group_chapter_refs:
            part_count = len(group_chapter_refs)
            for chapter_ref in group_chapter_refs:
                chapter_ref["part_count"] = part_count
            chapter_group_ref: dict[str, Any] = {
                "structure_id": structure_id,
                "title": title,
                "source_entry_id": group.get("source_entry_id"),
                "parent_entry_id": group.get("parent_entry_id"),
                "chapter_order": group["chapter_order"],
                "section_path": list(section_path),
                "first_page": group["first_page"],
                "last_page": group["last_page"],
                "chapter_refs": group_chapter_refs,
            }
            chapter_group_refs.append(chapter_group_ref)
    if not chapter_refs:
        raise ValueError(
            "no source-grounded learning units were extracted from the completed book"
        )
    return {
        "chapter_refs": chapter_refs,
        "chapter_group_refs": chapter_group_refs,
        "chapter_mapping_notes": sorted(set(chapter_mapping_notes)),
    }


async def synthesize_chapter_batch(
    storage: Any,
    state: dict[str, Any],
    synthesize_chapter: Callable[
        [dict[str, Any], dict[str, dict[str, Any]] | None],
        Awaitable[dict[str, Any]],
    ],
) -> dict[str, Any]:
    """Load a fan-out batch's evidence and aggregate per-chapter completion results."""
    chapter_batch = state.get("chapter_batch", [])
    pending_refs = []
    for ref in chapter_batch:
        if not await storage.exists(ref["artifact_key"]):
            pending_refs.append(ref)

    learning_units_by_id = None
    if pending_refs:
        unit_ids = list(
            dict.fromkeys(
                unit_id for ref in pending_refs for unit_id in ref["unit_ids"]
            )
        )
        unit_sources = [
            source for ref in pending_refs for source in ref.get("unit_sources", [])
        ]
        units = await read_learning_units(
            storage,
            state["book_id"],
            state["run_id"],
            unit_ids,
            unit_sources,
        )
        learning_units_by_id = dict(zip(unit_ids, units, strict=True))

    synthesized = []
    for ref in chapter_batch:
        output = await synthesize_chapter(
            {**state, "chapter_ref": ref},
            learning_units_by_id,
        )
        synthesized.extend(output.get("synthesized_chapters", []))
    return {"synthesized_chapters": synthesized}
