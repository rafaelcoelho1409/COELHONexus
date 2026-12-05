"""Pure helpers (no I/O) — which page slices are left to extract, and how a slice's output is kept."""
from __future__ import annotations
from . import entities, params, patterns

import re


def pending_slices(n_pages: int, done_pages: set[int], size: int) -> list[tuple[int, int]]:
    """`(first, last)` page ranges (1-based, inclusive) still to extract, at most `size` pages each. A run of pages not yet done is
    cut into slices, so a book that stopped half way (cancelled, killed by a redeploy) continues where it was and does not start over."""
    slices: list[tuple[int, int]] = []
    page = 1
    while page <= n_pages:
        if page in done_pages:
            page += 1
            continue
        last = page
        while last + 1 <= n_pages and last + 1 not in done_pages and last + 1 - page < size:
            last += 1
        slices.append((page, last))
        page = last + 1
    return slices


def figure_name(page_no: int, index: int) -> str:
    return params.FIGURE_NAME_FORMAT.format(page_no = page_no, index = index)


def epub_figure_name(section_no: int, index: int) -> str:
    return params.EPUB_FIGURE_NAME_FORMAT.format(section_no = section_no, index = index)


def epub_sections(markdown: str, navigation=()) -> tuple[entities.PageExtract, ...]:
    """Split converted EPUB Markdown at publisher-TOC chapter anchors when they map cleanly.

    TOC anchors are better section boundaries than a heading level inferred from
    whichever level happens to repeat most. The repeated-level rule remains a
    fallback for EPUBs with no usable navigation document.
    """
    lines = markdown.splitlines()
    headings = _epub_headings(lines)
    if not headings:
        return (_epub_unit(1, markdown.strip(), ()),)

    starts = _epub_section_starts(headings, navigation)
    units: list[entities.PageExtract] = []
    for index, (start, _level, _title) in enumerate(starts):
        end = starts[index + 1][0] if index + 1 < len(starts) else len(lines)
        unit_headings = tuple(
            (level, text)
            for line_no, level, text in headings
            if start <= line_no < end or (index == 0 and line_no < start)
        )
        units.append(_epub_unit(index + 1, "\n".join(lines[:end] if index == 0 else lines[start:end]).strip(), unit_headings))
    return tuple(units)


def _epub_navigation_starts(headings, navigation):
    """Return ordered heading anchors for chapter-like navigation entries."""
    if not navigation:
        return []
    explicit_chapters = [
        item for item in navigation
        if _looks_like_chapter_title(getattr(item, "title", ""))
        or _looks_like_chapter_title(getattr(item, "target_heading", ""))
    ]
    candidates = explicit_chapters
    if len(candidates) < 2:
        top_level = min(
            (getattr(item, "level", 1) for item in navigation),
            default = 1,
        )
        candidates = [item for item in navigation if getattr(item, "level", 1) == top_level]

    mapped = []
    previous_heading_index = -1
    for item in candidates:
        labels = [
            value for value in (
                getattr(item, "target_heading", ""),
                getattr(item, "title", ""),
            ) if isinstance(value, str) and value.strip()
        ]
        match = None
        for heading_index, (line_no, level, title) in enumerate(headings):
            if heading_index <= previous_heading_index:
                continue
            score = max((_heading_label_score(label, title) for label in labels), default = 0.0)
            if score >= 0.72 and (match is None or score > match[0]):
                match = (score, heading_index, (line_no, level, title))
        if match is None:
            continue
        previous_heading_index = match[1]
        mapped.append(match[2])

    unique = []
    seen_lines = set()
    for heading in mapped:
        if heading[0] not in seen_lines:
            unique.append(heading)
            seen_lines.add(heading[0])
    return unique if len(unique) >= 2 else []


def _looks_like_chapter_title(value: str) -> bool:
    return bool(re.match(
        r"^(?:(?:chapter|strategy|lesson|part)\s+)?(?:0*\d{1,3}|[ivxlcdm]+)(?:[.):\s—–-]|$)",
        value.strip(),
        re.IGNORECASE,
    ))


def _heading_label_score(label: str, heading: str) -> float:
    label_tokens = _heading_tokens(label)
    heading_tokens = _heading_tokens(heading)
    if not label_tokens or not heading_tokens:
        return 0.0
    if label_tokens == heading_tokens:
        return 1.0
    shared = label_tokens & heading_tokens
    if len(shared) < 2:
        return 0.0
    return 0.72 * len(shared) / len(heading_tokens) + 0.28 * len(shared) / len(label_tokens)


def _heading_tokens(value: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", value.casefold()))


def epub_section_level(markdown: str) -> int | None:
    """The repeated Markdown heading level used to split one EPUB into reader sections, if any."""
    headings = _epub_headings(markdown.splitlines())
    return _section_heading_level(headings) if headings else None


def epub_section_titles(markdown: str, navigation=()) -> tuple[str, ...]:
    """Heading titles used as section boundaries for the converted Markdown."""
    headings = _epub_headings(markdown.splitlines())
    return tuple(item[2] for item in _epub_section_starts(headings, navigation))


def is_epub_section_heading(title: str, boundary: str) -> bool:
    """Whether an item heading matches a Markdown boundary selected for EPUB splitting."""
    return _heading_label_score(boundary, title) >= 0.72


def _epub_section_starts(headings, navigation):
    if not headings:
        return []
    navigation_starts = _epub_navigation_starts(headings, navigation)
    if navigation_starts:
        return navigation_starts
    top_level = _section_heading_level(headings)
    return [heading for heading in headings if heading[1] == top_level]


def _epub_headings(lines: list[str]) -> list[tuple[int, int, str]]:
    headings: list[tuple[int, int, str]] = []
    in_fence = False
    fence_marker = ""
    for line_no, line in enumerate(lines):
        fence = patterns.CODE_FENCE_RE.match(line)
        if fence:
            marker = fence.group(1)
            if not in_fence:
                in_fence, fence_marker = True, marker[0]
            elif marker[0] == fence_marker:
                in_fence, fence_marker = False, ""
            continue
        if in_fence:
            continue
        heading = patterns.MARKDOWN_HEADING_RE.match(line)
        if heading:
            headings.append((line_no, len(heading.group(1)), heading.group(2).strip()))
    return headings


def markdown_heading_titles(markdown: str) -> list[str]:
    """Return Markdown heading text while ignoring fenced code examples."""
    return [row["title"] for row in markdown_heading_evidence(markdown)]


def markdown_heading_evidence(markdown: str) -> list[dict[str, int | str]]:
    """Return Markdown heading levels and titles while ignoring fenced code examples."""
    return [
        {"level": level, "title": title}
        for _line_no, level, title in _epub_headings(markdown.splitlines())
    ]


def _section_heading_level(headings: list[tuple[int, int, str]]) -> int:
    counts: dict[int, int] = {}
    for _line_no, level, _text in headings:
        counts[level] = counts.get(level, 0) + 1
    repeated_levels = [level for level, count in counts.items() if count > 1]
    return min(repeated_levels or counts)


def _epub_unit(page_no: int, markdown: str, headings: tuple[tuple[int, str], ...]) -> entities.PageExtract:
    return entities.PageExtract(
        page_no = page_no,
        markdown = markdown,
        headings = tuple(entities.Heading(level = level, text = text) for level, text in headings),
        tables = 0,
        pictures = 0,
        formulas = 0,
        figures = (),
    )


def strip_images(structured: dict) -> dict:
    """The structured document without the pictures' pixels: Docling embeds each picture as a base64 data URI, which would make
    the JSON many times the size of the text it describes. Pictures are kept as figure files; this leaves their place and bbox."""
    for picture in structured.get("pictures") or []:
        picture["image"] = None
    return structured
