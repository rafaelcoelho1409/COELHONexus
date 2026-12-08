"""Pure helpers for page-sliced PDF extraction."""

from __future__ import annotations
from . import params, patterns


def pending_slices(
    n_pages: int, done_pages: set[int], size: int
) -> list[tuple[int, int]]:
    """Return remaining 1-based inclusive page ranges, at most `size` pages each."""
    slices: list[tuple[int, int]] = []
    page = 1
    while page <= n_pages:
        if page in done_pages:
            page += 1
            continue
        last = page
        while (
            last + 1 <= n_pages
            and last + 1 not in done_pages
            and last + 1 - page < size
        ):
            last += 1
        slices.append((page, last))
        page = last + 1
    return slices


def figure_name(page_no: int, index: int) -> str:
    return params.FIGURE_NAME_FORMAT.format(page_no=page_no, index=index)


def markdown_heading_titles(markdown: str) -> list[str]:
    """Return Markdown heading text while ignoring fenced code examples."""
    return [row[2] for row in _markdown_headings(markdown.splitlines())]


def markdown_heading_evidence(markdown: str) -> list[dict[str, int | str]]:
    """Return Markdown heading levels and titles while ignoring fenced code examples."""
    return [
        {"level": level, "title": title}
        for _line_no, level, title in _markdown_headings(markdown.splitlines())
    ]


def _markdown_headings(lines: list[str]) -> list[tuple[int, int, str]]:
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


def strip_images(structured: dict) -> dict:
    """Remove embedded picture pixels from Docling JSON; extracted figures live as separate files."""
    for picture in structured.get("pictures") or []:
        picture["image"] = None
    return structured
