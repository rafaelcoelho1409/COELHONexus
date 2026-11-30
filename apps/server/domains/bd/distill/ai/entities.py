"""Typed artifact references and runtime contexts for BD Distill."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, NotRequired, TypedDict, cast


@dataclass(frozen = True, slots = True)
class DistillRetrievalContext:
    """Runtime identity and accounting data passed to Distill source retrievers."""

    book_id: str
    run_id: str
    model: Any = None
    counter_run_id: str | None = None
    counter_node_prefix: str = "distill_retrieval"


class SourcePage(TypedDict):
    page_number: int
    processed_page_number: NotRequired[int]
    source_key: str
    source_sha256: str
    section_path: list[str]
    disposition: str
    review_required: bool
    content_role: NotRequired[str]
    figures: NotRequired[list[str]]


class UnitRef(TypedDict):
    unit_id: str
    input_key: str
    page_number: int
    processed_page_number: NotRequired[int]
    section_path: list[str]
    source_sha256: str
    text_sha256: str
    char_start: int
    char_end: int
    existing_artifact: NotRequired[bool]
    learning_unit_ids: NotRequired[list[str]]


def merge_unique_unit_refs(left: list[UnitRef], right: list[UnitRef]) -> list[UnitRef]:
    """Merge source-unit refs by ID so nested graph pass-throughs stay idempotent."""
    merged_by_id: dict[str, UnitRef] = {}
    for ref in (*left, *right):
        unit_id = ref.get("unit_id")
        if not isinstance(unit_id, str) or not unit_id:
            raise ValueError("source-unit references must have a non-empty unit_id")
        previous = merged_by_id.get(unit_id)
        if previous is None:
            merged_by_id[unit_id] = ref
            continue
        merged = cast(UnitRef, {**previous, **ref})
        learning_unit_ids = list(dict.fromkeys(
            [*previous.get("learning_unit_ids", []), *ref.get("learning_unit_ids", [])]
        ))
        if learning_unit_ids:
            merged["learning_unit_ids"] = learning_unit_ids
        merged_by_id[unit_id] = merged
    return list(merged_by_id.values())


class ChapterRef(TypedDict):
    chapter_id: str
    artifact_key: str
    input_key: str
    section_path: list[str]
    part_index: int
    first_page: int
    last_page: int
    unit_ids: list[str]
    structure_id: NotRequired[str]
    title: NotRequired[str]
    part_count: NotRequired[int]
    existing_artifact: NotRequired[bool]
    unit_sources: NotRequired[list[dict[str, str]]]


class ChapterRetrievalRef(TypedDict):
    retrieval_id: str
    title: str
    section_path: list[str]
    first_page: int
    last_page: int
    processed_page_from: int
    processed_page_to: int
    chapter_refs: list[ChapterRef]
    structure_id: NotRequired[str]


class ChapterRetrievalResult(TypedDict):
    retrieval_id: str
    chapter_ids: list[str]
    query: str
    evidence: list[dict[str, Any]]
    source_status: dict[str, str]
    source_queries: dict[str, list[str]]


class LogicalChapterRef(TypedDict):
    """One source chapter composed from bounded synthesis parts."""

    chapter_id: str
    retrieval_id: str
    structure_id: str
    title: str
    section_path: list[str]
    first_page: int
    last_page: int
    unit_ids: list[str]
    chapter_refs: list[ChapterRef]
    review_flags: NotRequired[list[str]]
    uncovered_unit_ids: NotRequired[list[str]]


def merge_unique_chapter_refs(
    left: list[ChapterRef],
    right: list[ChapterRef],
) -> list[ChapterRef]:
    """Merge chapter refs by ID so graph retries and parallel joins stay idempotent."""
    merged_by_id: dict[str, ChapterRef] = {}
    for ref in (*left, *right):
        chapter_id = ref.get("chapter_id")
        if not isinstance(chapter_id, str) or not chapter_id:
            raise ValueError("chapter references must have a non-empty chapter_id")
        previous = merged_by_id.get(chapter_id)
        if previous is None:
            merged_by_id[chapter_id] = ref
            continue
        if any(
            previous.get(field) != ref.get(field)
            for field in (
                "artifact_key",
                "input_key",
                "section_path",
                "part_index",
                "first_page",
                "last_page",
                "unit_ids",
            )
        ):
            raise ValueError(f"chapter {chapter_id!r} has conflicting artifact references")
        merged_by_id[chapter_id] = cast(ChapterRef, {**previous, **ref})
    return list(merged_by_id.values())


def merge_unique_chapter_retrieval_results(
    left: list[ChapterRetrievalResult],
    right: list[ChapterRetrievalResult],
) -> list[ChapterRetrievalResult]:
    """Merge retrieval results by logical source chapter across graph fan-out branches."""
    merged_by_id: dict[str, ChapterRetrievalResult] = {}
    for result in (*left, *right):
        retrieval_id = result.get("retrieval_id")
        if not isinstance(retrieval_id, str) or not retrieval_id:
            raise ValueError("chapter retrieval results must have a non-empty retrieval_id")
        merged_by_id[retrieval_id] = cast(
            ChapterRetrievalResult,
            {**merged_by_id.get(retrieval_id, {}), **result},
        )
    return list(merged_by_id.values())


def merge_unique_logical_chapter_refs(
    left: list[LogicalChapterRef],
    right: list[LogicalChapterRef],
) -> list[LogicalChapterRef]:
    """Merge logical chapter references idempotently across graph branches."""
    merged_by_id: dict[str, LogicalChapterRef] = {}
    for ref in (*left, *right):
        chapter_id = ref.get("chapter_id")
        if not isinstance(chapter_id, str) or not chapter_id:
            raise ValueError("logical chapter references must have a non-empty chapter_id")
        previous = merged_by_id.get(chapter_id)
        if previous is None:
            merged_by_id[chapter_id] = ref
            continue
        if any(
            previous.get(field) != ref.get(field)
            for field in ("retrieval_id", "structure_id", "chapter_refs", "unit_ids")
        ):
            raise ValueError(f"logical chapter {chapter_id!r} has conflicting references")
        merged_by_id[chapter_id] = cast(LogicalChapterRef, {**previous, **ref})
    return list(merged_by_id.values())
