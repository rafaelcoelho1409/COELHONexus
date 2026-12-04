"""Pure helpers (no I/O) — a book outline as a clean tree, and where a reader unit sits in it."""
from __future__ import annotations
from collections import Counter
import re

from . import entities, params


def entries_from_rows(rows: list[tuple[int, str, int | None]]) -> list[entities.OutlineEntry]:
    """Entries from `(level, title, page_index)` rows as the PDF reader gives them: levels count from 0 and page indexes from 0.
    A bookmark that points nowhere has no page and is left out."""
    return [
        entities.OutlineEntry(level = level + 1, title = title or "", page = page_index + 1)
        for level, title, page_index in rows
        if page_index is not None
    ]


def normalize(entries: list[entities.OutlineEntry], n_pages: int) -> list[entities.OutlineEntry]:
    """The outline a book can be trusted to have: no untitled or out-of-range entries, whitespace collapsed, and levels that start
    at 1 and never go more than one deeper than the entry before (a PDF that jumps from a chapter to a sub-sub-section gets the
    sub-section level). Document order is kept."""
    out: list[entities.OutlineEntry] = []
    previous_level = 0
    for entry in entries:
        title = " ".join(entry.title.split())[: params.TITLE_MAX_CHARS]
        if not title or not 1 <= entry.page <= n_pages:
            continue
        level = max(1, min(entry.level, previous_level + 1))
        candidate = entities.OutlineEntry(level = level, title = title, page = entry.page)
        if out and out[-1] == candidate:
            continue
        out.append(candidate)
        previous_level = level
    return out


def section_path(entries: list[entities.OutlineEntry], page: int) -> list[str]:
    """The titles from the top-level section down to the deepest one in effect on `page`: the last entry at each level that starts
    on or before it."""
    stack: list[entities.OutlineEntry] = []
    for entry in entries:
        if entry.page > page:
            continue
        while stack and stack[-1].level >= entry.level:
            stack.pop()
        stack.append(entry)
    return [entry.title for entry in stack]


def chapter_ranges(entries: list[entities.OutlineEntry], n_pages: int, level: int | None = None) -> list[dict]:
    """The sections at `level` as page ranges: each runs to the page before the next one at that level or above, the last to the
    end of the book. Pages before the first section belong to none."""
    if level is None:
        top_level_entries = [entry for entry in entries if entry.level == 1]
        second_level_entries = [entry for entry in entries if entry.level == 2]
        top_level_count = len(top_level_entries)
        second_level_count = len(second_level_entries)
        repeated_parent_titles = Counter(
            " ".join(entry.title.casefold().split())
            for entry in top_level_entries
            if entry.title.strip()
        )
        repeated_parent_title, repeated_parent_count = (
            repeated_parent_titles.most_common(1)[0] if repeated_parent_titles else ("", 0)
        )
        repeated_parent_pages = {
            entry.page for entry in top_level_entries
            if " ".join(entry.title.casefold().split()) == repeated_parent_title
        }
        recurring_parent_with_children = (
            repeated_parent_count >= 3
            and len(repeated_parent_pages) >= 3
            and repeated_parent_count * 5 >= top_level_count * 3
            and second_level_count * 2 >= repeated_parent_count
            and len({" ".join(entry.title.casefold().split()) for entry in second_level_entries}) >= 3
            and len({entry.page for entry in second_level_entries}) >= 3
        )
        explicit_chapters = []
        ambiguous_numbered: dict[int, list[tuple[int, entities.OutlineEntry]]] = {}
        for entry in entries:
            title = entry.title.strip()
            if (
                recurring_parent_with_children
                and entry.level == 1
                and " ".join(title.casefold().split()) == repeated_parent_title
            ):
                continue
            if re.match(r"^(?:chapter|appendix)\s+", title, re.IGNORECASE):
                explicit_chapters.append(entry)
                continue
            numbered = re.match(
                r"^(?:(?P<kind>chapter|strategy)\s+)?0*(?P<number>\d{1,3})"
                r"(?P<separator>[.)]\s*|\s*[:—–-]\s*|\s+)[^\W\d_]",
                title,
                re.IGNORECASE,
            )
            if numbered is None:
                continue
            if numbered.group("kind") or numbered.group("separator").strip() in {".", ")", ":", "—", "–", "-"}:
                explicit_chapters.append(entry)
            else:
                ambiguous_numbered.setdefault(entry.level, []).append((int(numbered.group("number")), entry))

        # A numeric prefix alone is not a chapter marker. Keep unpunctuated numbering only when
        # the outline itself establishes a numbered sequence.
        for numbered_rows in ambiguous_numbered.values():
            numbered_by_value: dict[int, entities.OutlineEntry] = {}
            for number, entry in numbered_rows:
                numbered_by_value.setdefault(number, entry)
            numbered_sequence = []
            for expected_number in range(1, max(numbered_by_value, default = 0) + 1):
                entry = numbered_by_value.get(expected_number)
                if entry is None:
                    break
                numbered_sequence.append(entry)
            if len(numbered_sequence) >= 3:
                explicit_chapters.extend(numbered_sequence)

        if explicit_chapters:
            # Sorting is stable, so same-page headings retain their source outline order.
            explicit_chapters.sort(key = lambda entry: entry.page)
            return [
                {
                    "title": entry.title,
                    "first_page": entry.page,
                    "last_page": max(
                        entry.page,
                        explicit_chapters[index + 1].page - 1
                        if index + 1 < len(explicit_chapters)
                        else n_pages,
                    ),
                }
                for index, entry in enumerate(explicit_chapters)
            ]
        part_levels = [
            entry.level for entry in entries
            if re.match(r"^part\s+(?:[ivxlcdm]+|\d+|one|two|three|four|five)\b", entry.title, re.IGNORECASE)
        ]
        if part_levels and second_level_count >= 2:
            level = min(part_levels) + 1
        elif recurring_parent_with_children:
            # Source units can repeat a parent title while distinct child headings carry the
            # chapter boundaries.
            level = 2
        elif top_level_count <= 2 and second_level_count >= 3:
            level = 2
        else:
            level = 1
    starts = [(i, entry) for i, entry in enumerate(entries) if entry.level <= level]
    ranges: list[dict] = []
    for position, (_, entry) in enumerate(starts):
        if entry.level != level:
            continue
        end = starts[position + 1][1].page - 1 if position + 1 < len(starts) else n_pages
        ranges.append({"title": entry.title, "first_page": entry.page, "last_page": max(entry.page, end)})
    return ranges


def to_dicts(entries: list[entities.OutlineEntry] | tuple[entities.OutlineEntry, ...]) -> list[dict]:
    return [{"level": entry.level, "title": entry.title, "page": entry.page} for entry in entries]


def from_dicts(rows: list[dict]) -> list[entities.OutlineEntry]:
    return [entities.OutlineEntry(level = int(r["level"]), title = str(r["title"]), page = int(r["page"])) for r in rows]


def from_content_units(units) -> list[entities.OutlineEntry]:
    """Build the section tree from heading metadata attached to ordered extracted units."""
    n_units = len(units)
    entries = [
        entities.OutlineEntry(level = heading.level, title = heading.text, page = unit.page_no)
        for unit in units
        for heading in unit.headings
    ]
    return normalize(entries, n_units)


def from_epub_navigation(units, navigation: tuple[entities.EpubNavigationEntry, ...]) -> list[entities.OutlineEntry]:
    """Map publisher TOC entries onto extracted EPUB reader units."""
    return map_epub_navigation(units, navigation)[0]


def map_epub_navigation(
    units,
    navigation: tuple[entities.EpubNavigationEntry, ...],
) -> tuple[list[entities.OutlineEntry], int]:
    """Map publisher navigation to reader units and return the number of mapped TOC entries."""
    if not units or not navigation:
        return [], 0

    unit_headings = {}
    for unit in units:
        headings = [
            heading.text.strip()
            for heading in unit.headings
            if isinstance(heading.text, str) and heading.text.strip()
        ]
        unit_headings[unit.page_no] = headings

    mapped_entries: list[tuple[entities.EpubNavigationEntry, entities.OutlineEntry]] = []
    previous_page = 1
    seen: set[tuple[int, str]] = set()
    for navigation_entry in navigation:
        label = _outline_tokens(navigation_entry.title)
        if not label:
            continue
        best_page = None
        best_heading = ""
        best_score = 0.0
        for page_no, headings in unit_headings.items():
            if page_no < previous_page:
                continue
            for heading in headings:
                heading_tokens = _outline_tokens(heading)
                score = max(
                    _navigation_heading_score(label, heading_tokens),
                    _navigation_heading_score(_outline_tokens(navigation_entry.target_heading), heading_tokens),
                )
                if score > best_score:
                    best_page = page_no
                    best_heading = heading
                    best_score = score
        if best_page is None or best_score < 0.72:
            continue
        title = " ".join(navigation_entry.title.split())[:params.TITLE_MAX_CHARS]
        key = (best_page, " ".join(_outline_tokens(title)))
        if key in seen:
            continue
        seen.add(key)
        mapped_entries.append((
            navigation_entry,
            entities.OutlineEntry(
                level = max(1, min(navigation_entry.level, 8)),
                title = title or best_heading[:params.TITLE_MAX_CHARS],
                page = best_page,
            ),
        ))
        previous_page = best_page

    entries: list[entities.OutlineEntry] = []
    active_part: entities.OutlineEntry | None = None
    numbered_since_part = False
    for navigation_entry, entry in mapped_entries:
        part_match = re.match(r"^part\s+([ivxlcdm]+|\d+)\b", entry.title, re.IGNORECASE)
        if part_match is not None:
            part_page = _part_marker_page(part_match.group(1), entry.page, unit_headings)
            if part_page is not None:
                entry = entities.OutlineEntry(level = entry.level, title = entry.title, page = part_page)
            active_part = entry
            numbered_since_part = False
            entries.append(entry)
            continue
        number_match = re.match(
            r"^(?:(?:chapter|strategy)\s+)?0*(\d{1,3})(?:[.):\s—–-]|$)",
            navigation_entry.title.strip(),
            re.IGNORECASE,
        )
        if number_match is not None:
            marker_page = _number_marker_page(
                int(number_match.group(1)),
                entry.page,
                unit_headings,
            )
            page = marker_page or entry.page
            if active_part is not None and not numbered_since_part:
                page = min(page, active_part.page)
            numbered_since_part = True
            entry = entities.OutlineEntry(level = entry.level, title = entry.title, page = page)
        entries.append(entry)

    return normalize(entries, len(units)), len(mapped_entries)


def assess_outline(
    entries: list[entities.OutlineEntry],
    n_units: int,
    *,
    source: str,
    source_entry_count: int | None = None,
    mapped_entry_count: int | None = None,
    selected_source: str | None = None,
    fallback_reason: str | None = None,
) -> dict:
    """Describe whether extracted source structure has enough page-backed boundaries to trust."""
    valid_entries = [entry for entry in entries if 1 <= entry.page <= n_units and entry.title.strip()]
    expected = len(valid_entries) if source_entry_count is None else max(0, source_entry_count)
    mapped = len(valid_entries) if mapped_entry_count is None else max(0, min(mapped_entry_count, expected))
    distinct_boundaries = len({entry.page for entry in valid_entries})
    chapters = chapter_ranges(valid_entries, n_units)
    chapter_count = len(chapters)
    issues = []
    if any(left.page > right.page for left, right in zip(valid_entries, valid_entries[1:])):
        issues.append("source_outline_page_order_regresses")
    if expected == 0:
        issues.append("source_outline_missing")
    elif mapped == 0:
        issues.append("no_source_entries_mapped")
    elif mapped < expected:
        issues.append("source_entries_unmapped")
    if distinct_boundaries < 2:
        issues.append("fewer_than_two_distinct_page_boundaries")
    if n_units >= 20 and chapter_count <= 1:
        issues.append("outline_collapsed_to_one_or_fewer_chapters")
    if n_units >= 100 and chapter_count <= 2:
        issues.append("few_chapter_boundaries_for_long_book")
    if chapter_count == 0 and valid_entries:
        issues.append("no_chapter_ranges")

    coverage = round(mapped / expected, 4) if expected else 0.0
    if not valid_entries:
        status = "missing" if expected == 0 else "unmapped"
    elif "source_outline_page_order_regresses" in issues:
        status = "unusable"
    elif chapter_count <= 1 and (n_units >= 20 or expected >= 3):
        status = "collapsed"
    elif n_units >= 100 and chapter_count <= 2:
        status = "sparse"
    elif chapter_count >= 2 and coverage >= 0.8:
        status = "usable"
    elif chapter_count >= 2:
        status = "partial"
    else:
        status = "sparse"
    return {
        "schema_version": 1,
        "source": source,
        "selected_source": selected_source or source,
        "status": status,
        "source_entry_count": expected,
        "mapped_entry_count": mapped,
        "mapping_coverage": coverage,
        "reader_unit_count": n_units,
        "outline_entry_count": len(valid_entries),
        "distinct_page_boundaries": distinct_boundaries,
        "chapter_count": chapter_count,
        "issues": issues,
        "fallback_reason": fallback_reason,
    }


def align_outline_to_headings(
    entries: list[entities.OutlineEntry],
    headings_by_page: dict[int, list[str]],
    n_pages: int,
    *,
    max_page_distance: int = 2,
) -> tuple[list[entities.OutlineEntry], int]:
    """Align bookmark pages to nearby extracted heading pages when their titles strongly agree."""
    adjusted = []
    matched = 0
    previous_page = 1
    for entry in entries:
        best = (0.0, entry.page)
        for page in range(max(1, entry.page - max_page_distance), min(n_pages, entry.page + max_page_distance) + 1):
            for heading in headings_by_page.get(page, []):
                score = _navigation_heading_score(_outline_tokens(entry.title), _outline_tokens(heading))
                if score > best[0] or (score == best[0] and abs(page - entry.page) < abs(best[1] - entry.page)):
                    best = (score, page)
        page = best[1] if best[0] >= 0.8 else entry.page
        if best[0] >= 0.8:
            matched += 1
        page = max(previous_page, page)
        adjusted.append(entities.OutlineEntry(level = entry.level, title = entry.title, page = page))
        previous_page = page
    return normalize(adjusted, n_pages), matched


def _outline_tokens(value: str) -> list[str]:
    normalized = value.casefold().replace("&", " and ")
    without_number_prefix = re.sub(
        r"\b(?:chapter|part|strategy)\s+(?:\d+|[ivxlcdm]+)\b",
        " ",
        normalized,
    )
    if without_number_prefix.strip():
        normalized = without_number_prefix
    return re.findall(r"[a-z0-9]+", normalized)


def _navigation_heading_score(label: list[str], heading: list[str]) -> float:
    if not label or not heading:
        return 0.0
    label_set = set(label)
    heading_set = set(heading)
    if label_set == heading_set:
        return 1.0
    shared = label_set & heading_set
    if len(shared) < 2:
        return 0.0
    heading_coverage = len(shared) / len(heading_set)
    label_coverage = len(shared) / len(label_set)
    return 0.72 * heading_coverage + 0.28 * label_coverage


def _number_marker_page(number: int, title_page: int, unit_headings: dict[int, list[str]]) -> int | None:
    marker = re.compile(rf"^\s*0*{number}[.)]?\s*$")
    candidates = [
        page_no for page_no, headings in unit_headings.items()
        if max(1, title_page - 2) <= page_no <= title_page
        and any(marker.fullmatch(heading) for heading in headings)
    ]
    return max(candidates) if candidates else None


def _part_marker_page(part_number: str, title_page: int, unit_headings: dict[int, list[str]]) -> int | None:
    marker = re.compile(rf"^\s*part\s+{re.escape(part_number)}(?:\s|$)", re.IGNORECASE)
    candidates = [
        page_no for page_no, headings in unit_headings.items()
        if max(1, title_page - 2) <= page_no <= title_page
        and any(marker.match(heading) for heading in headings)
    ]
    return min(candidates) if candidates else None
