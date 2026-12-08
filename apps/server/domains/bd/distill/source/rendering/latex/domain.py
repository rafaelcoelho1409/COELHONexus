"""Build a safe, semantic Pandoc document from the validated report model."""

from __future__ import annotations
import domains
from . import entities, params, patterns

import json
import re
from datetime import datetime, UTC
from typing import Any


def _inlines(value: str) -> list[dict[str, Any]]:
    """Encode plain text as Pandoc inline nodes so source text is never raw markup."""
    value = domains.bd.distill.source.rendering.domain.remove_book_page_locator_bullets(
        value
    )
    result: list[dict[str, Any]] = []
    for token in re.findall(r"[^\s]+|\r\n|\r|\n|[^\S\r\n]+", value):
        if token in {"\n", "\r", "\r\n"}:
            result.append({"t": "SoftBreak"})
        elif token.isspace():
            result.append({"t": "Space"})
        elif token:
            result.append({"t": "Str", "c": token})
    return result


def _strong(value: str) -> dict[str, Any]:
    return {"t": "Strong", "c": _inlines(value)}


def _link(label: str, url: str) -> dict[str, Any]:
    return {"t": "Link", "c": [["", [], []], _inlines(label), [url, ""]]}


def _para(value: str | list[dict[str, Any]]) -> dict[str, Any]:
    return {"t": "Para", "c": _inlines(value) if isinstance(value, str) else value}


def _header(level: int, value: str) -> dict[str, Any]:
    return {"t": "Header", "c": [level, ["", [], []], _inlines(value)]}


def _bullet_list(items: list[str | list[dict[str, Any]]]) -> dict[str, Any]:
    retained_items = [
        item
        for item in items
        if not (
            isinstance(item, str)
            and domains.bd.distill.source.rendering.domain.is_book_page_locator_bullet(
                item
            )
        )
    ]
    if not retained_items:
        return {"t": "BulletList", "c": []}
    return {
        "t": "BulletList",
        "c": [[_para(item)] for item in retained_items],
    }


def _ordered_list(items: list[list[dict[str, Any]]]) -> dict[str, Any]:
    return {
        "t": "OrderedList",
        "c": [
            [1, {"t": "DefaultStyle"}, {"t": "DefaultDelim"}],
            [[_para(item)] for item in items],
        ],
    }


def _safe_equation(value: str) -> bool:
    """Allow a conservative math subset; reject TeX commands with file or execution effects."""
    if (
        not value
        or len(value) > 2_000
        or any(character in value for character in "\x00$#")
        or "^^" in value
    ):
        return False
    if value.count("{") != value.count("}"):
        return False
    environment_stack = []
    environments = []
    for operation, environment in patterns._MATH_ENVIRONMENT_RE.findall(value):
        if environment not in params.SAFE_MATH_ENVIRONMENTS:
            return False
        environments.append(environment)
        if operation == "begin":
            environment_stack.append(environment)
        elif not environment_stack or environment_stack.pop() != environment:
            return False
    if environment_stack:
        return False
    for command in patterns._MATH_COMMAND_RE.findall(value):
        if (
            command not in params.SAFE_MATH_COMMANDS
            and command not in params.SAFE_MATH_SYMBOL_COMMANDS
        ):
            return False
    allowed_symbols = " \t\r\n{}[]()=+-*/_^.,:;|<>!&'`~\\"
    if any(
        not character.isalnum() and character not in allowed_symbols
        for character in value
    ):
        return False
    return not (
        "&" in value
        and not any(
            environment in params.SAFE_MATH_ENVIRONMENTS - {"cases"}
            for environment in environments
        )
    )


def _math(value: str) -> dict[str, Any]:
    return {"t": "Math", "c": [{"t": "DisplayMath"}, value]}


def _source_label(reference: domains.bd.distill.ai.schemas.SourceRef) -> str:
    section = " › ".join(reference.section_path)
    parts = [f"Book page {reference.page_number}"]
    if section:
        parts.append(section)
    return " · ".join(parts)


def _evidence_blocks(
    evidence: list[domains.bd.distill.ai.schemas.EvidenceQuote]
    | list[domains.bd.distill.ai.schemas.SourceRef],
) -> list[dict[str, Any]]:
    if not evidence:
        return []
    return [
        _header(4, "Evidence excerpts"),
        _bullet_list([f"Page {item.page_number}: “{item.quote}”" for item in evidence]),
    ]


def _external_source_blocks(
    source_ids: list[str],
    external_sources: dict[str, domains.bd.distill.ai.schemas.ResearchSource],
) -> list[dict[str, Any]]:
    links = [
        _link(source.title, source.url)
        for source_id in dict.fromkeys(source_ids)
        if (source := external_sources.get(source_id)) is not None
    ]
    if not links:
        return []
    content: list[dict[str, Any]] = []
    for index, link in enumerate(links):
        if index:
            content.append({"t": "Str", "c": ";"})
            content.append({"t": "Space"})
        content.append(link)
    return [_para([_strong("External sources: "), *content])]


def _research_finding_blocks(
    finding: domains.bd.distill.ai.schemas.ResearchFinding,
    external_sources: dict[str, domains.bd.distill.ai.schemas.ResearchSource],
) -> list[dict[str, Any]]:
    blocks = [
        _header(3, finding.title),
        _para(finding.summary),
        _para(
            [
                _strong("Relation to the book: "),
                *_inlines(
                    f"{finding.relation_to_book} — {finding.relevance_to_book}",
                ),
            ]
        ),
    ]
    if finding.evidence_quotes:
        blocks.extend(
            [
                _header(4, "Verified source passages"),
                _bullet_list(
                    [
                        f"{quote.quote} — {quote.locator or 'Source passage'}"
                        for quote in finding.evidence_quotes
                    ]
                ),
            ]
        )
    blocks.extend(_external_source_blocks(finding.source_ids, external_sources))
    return blocks


def _research_source_blocks(
    source: domains.bd.distill.ai.schemas.ResearchSource,
) -> list[dict[str, Any]]:
    accessed = datetime.fromtimestamp(source.accessed_at, UTC).date().isoformat()
    details = f"{source.publisher or source.provider_id} · Accessed {accessed}"
    if source.published_at:
        details += f" · Published {source.published_at}"
    return [
        _header(3, source.title),
        _para([_link(source.title, source.url)]),
        _para(source.snippet),
        _para(details),
    ]


def _lesson_blocks(
    lesson: domains.bd.distill.ai.schemas.ReportLesson,
    external_sources: dict[str, domains.bd.distill.ai.schemas.ResearchSource],
) -> list[dict[str, Any]]:
    blocks = [
        _header(3, lesson.title),
        _para(lesson.explanation),
    ]
    blocks.extend(_external_source_blocks(lesson.external_source_ids, external_sources))
    return blocks


def _visual_image(filename: str, alt: str) -> dict[str, Any]:
    image_path = (
        f"assets/{filename.removesuffix('.svg')}.pdf"
        if filename.endswith(".svg")
        else f"assets/{filename}"
    )
    return _para(
        [
            {
                "t": "Image",
                "c": [["", [], [["width", "92%"]]], _inlines(alt), [image_path, ""]],
            }
        ]
    )


def _safe_png_dimensions(image: bytes) -> bool:
    if (
        not image.startswith(b"\x89PNG\r\n\x1a\n")
        or len(image) < 24
        or image[12:16] != b"IHDR"
    ):
        return False
    width = int.from_bytes(image[16:20], "big")
    height = int.from_bytes(image[20:24], "big")
    return (
        width > 0 and height > 0 and width * height <= params.MAX_SOURCE_FIGURE_PIXELS
    )


def _add_svg_asset(
    svg: str, assets: list[entities.ReportAsset], alt: str
) -> dict[str, Any] | None:
    if not svg:
        return None
    content = svg.encode("utf-8")
    vector_asset_count = sum(asset.filename.endswith(".svg") for asset in assets)
    if (
        len(content) > params.MAX_SVG_BYTES
        or len(assets) >= params.MAX_ASSET_COUNT
        or vector_asset_count >= params.MAX_VECTOR_ASSET_COUNT
    ):
        return None
    filename = f"visual-{len(assets) + 1:04d}.svg"
    assets.append(entities.ReportAsset(filename, "image/svg+xml", content))
    return _visual_image(filename, alt)


def _add_source_figure(
    figure: domains.bd.distill.ai.schemas.ReportSourceFigure,
    source_figure_data: dict[str, bytes],
    assets: list[entities.ReportAsset],
) -> dict[str, Any] | None:
    image = source_figure_data.get(figure.figure_name)
    if (
        image is None
        or not _safe_png_dimensions(image)
        or len(image)
        > domains.bd.distill.source.rendering.params.MAX_INLINE_SOURCE_FIGURE_BYTES
        or len(assets) >= params.MAX_ASSET_COUNT
    ):
        return None
    filename = f"source-figure-{len(assets) + 1:04d}.png"
    assets.append(entities.ReportAsset(filename, "image/png", image))
    return _visual_image(filename, f"Book figure: {figure.caption}")


def _diagram_blocks(
    diagram: domains.bd.distill.ai.schemas.DiagramSpec,
    assets: list[entities.ReportAsset],
) -> list[dict[str, Any]]:
    blocks = [_header(3, diagram.title), _para(diagram.accessible_description)]
    image = _add_svg_asset(
        domains.bd.distill.source.rendering.domain.diagram_svg(
            diagram, f"latex-diagram-{len(assets) + 1}"
        ),
        assets,
        diagram.accessible_description,
    )
    if image is not None:
        blocks.append(image)
    return blocks


def _equation_blocks(
    equation: domains.bd.distill.ai.schemas.EquationBlock,
) -> list[dict[str, Any]]:
    blocks = [_header(3, equation.title)]
    if _safe_equation(equation.latex):
        blocks.append(_para([_math(equation.latex)]))
    else:
        blocks.extend(
            [
                _para(
                    "The equation source contained unsupported TeX commands and is shown as literal text for safety."
                ),
                _para(equation.latex),
            ]
        )
    blocks.append(_para(equation.explanation))
    blocks.append(
        _para(
            f"Attribution: {'Agent inference' if equation.attribution == 'agent_inference' else 'Book claim'}"
        )
    )
    if equation.assumptions:
        blocks.extend([_header(4, "Assumptions"), _bullet_list(equation.assumptions)])
    blocks.extend(_evidence_blocks(equation.evidence))
    return blocks


def _chart_blocks(
    chart: domains.bd.distill.ai.schemas.ChartSpec,
    assets: list[entities.ReportAsset],
    external_sources: dict[str, domains.bd.distill.ai.schemas.ResearchSource],
) -> list[dict[str, Any]]:
    blocks = [
        _header(3, chart.title),
        _para(chart.caption),
        _para(
            [
                _strong("How to read this visual: "),
                *_inlines(chart.accessible_description),
            ]
        ),
    ]
    if chart.external_source_ids:
        blocks.append(
            _para(
                "Current external data; not evidence for claims attributed to the book."
            )
        )
    image = _add_svg_asset(
        domains.bd.distill.source.rendering.domain.chart_svg(
            chart, f"latex-chart-{len(assets) + 1}"
        ),
        assets,
        chart.accessible_description,
    )
    if image is not None:
        blocks.append(image)
    blocks.append(_header(4, chart.dataset.title))
    row_items = []
    for row_index, row in enumerate(chart.dataset.rows, start=1):
        values = [
            f"{column.name}: {row.values.get(column.name, '')}"
            for column in chart.dataset.columns
        ]
        evidence_parts = [
            f"Book p. {item.page_number}: “{item.quote}”" for item in row.evidence
        ]
        evidence_parts.extend(
            f"{external_sources[item.source_id].title if item.source_id in external_sources else item.source_id}: “{item.quote}”"
            for item in row.external_evidence
        )
        evidence = "; ".join(evidence_parts)
        row_items.append(
            f"Row {row_index} — " + " · ".join(values) + f". Evidence: {evidence}"
        )
    blocks.append(_ordered_list([_inlines(item) for item in row_items]))
    blocks.extend(_external_source_blocks(chart.external_source_ids, external_sources))
    if chart.dataset.transformations:
        blocks.append(
            _para(
                [
                    _strong("Transformations: "),
                    *_inlines("; ".join(chart.dataset.transformations)),
                ]
            )
        )
    if chart.dataset.assumptions:
        blocks.extend(
            [_header(4, "Data assumptions"), _bullet_list(chart.dataset.assumptions)]
        )
    return blocks


def _timeline_blocks(
    timeline: domains.bd.distill.ai.schemas.ReportTimeline,
) -> list[dict[str, Any]]:
    blocks = [_header(3, timeline.title), _para(timeline.accessible_description)]
    items = []
    for event in timeline.events:
        evidence = "; ".join(
            f"p. {item.page_number}: “{item.quote}”" for item in event.source_refs
        )
        items.append(
            _inlines(
                f"{event.date_or_order} — {event.label}: {event.description} "
                f"({'agent inference' if event.attribution == 'agent_inference' else 'book claim'}). Evidence: {evidence}"
            )
        )
    blocks.append(_ordered_list(items))
    return blocks


def _map_blocks(
    map_spec: domains.bd.distill.ai.schemas.GeoMapSpec,
    assets: list[entities.ReportAsset],
) -> list[dict[str, Any]]:
    blocks = [_header(3, map_spec.title), _para(map_spec.accessible_description)]
    image = _add_svg_asset(
        domains.bd.distill.source.rendering.domain.map_svg(
            map_spec, f"latex-map-{len(assets) + 1}"
        ),
        assets,
        map_spec.accessible_description,
    )
    if image is not None:
        blocks.append(image)
    items = []
    for feature in map_spec.geojson.features:
        properties = feature.properties
        evidence = "; ".join(
            f"p. {item.page_number}: “{item.quote}”" for item in properties.evidence
        )
        items.append(
            f"{properties.label}: {properties.description or 'No additional description.'} "
            f"({'agent inference' if properties.attribution == 'agent_inference' else 'book claim'}). "
            f"Evidence: {evidence}"
        )
    blocks.append(_bullet_list(items))
    return blocks


def _lesson_list(
    title: str,
    lessons: list[domains.bd.distill.ai.schemas.ReportLesson],
    external_sources: dict[str, domains.bd.distill.ai.schemas.ResearchSource],
) -> list[dict[str, Any]]:
    if not lessons:
        return []
    blocks = [_header(2, title)]
    for lesson in lessons:
        blocks.extend(_lesson_blocks(lesson, external_sources))
    return blocks


def build_document(
    report: domains.bd.distill.ai.schemas.StudyGuideDocument,
    source_figure_data: dict[str, bytes] | None = None,
) -> entities.LatexDocument:
    """Convert the report into structured Pandoc JSON and local image assets."""
    source_figure_data = source_figure_data or {}
    assets: list[entities.ReportAsset] = []
    blocks: list[dict[str, Any]] = []
    external_sources = {
        source.source_id: source for source in report.research_context.sources
    }

    blocks.extend(
        [
            _header(1, "Executive overview"),
            _para(
                f"{len(report.chapters)} chapters · {report.selected_page_count} selected pages "
                f"of {report.source_page_count} source pages"
            ),
            _header(2, "Central thesis"),
            _para(report.central_thesis),
            _para(
                f"Attribution: {'Agent inference' if report.central_thesis_attribution == 'agent_inference' else 'Book claim'}"
            ),
        ]
    )
    if report.review_required:
        blocks.append(
            _para(
                "Editorial review: verify this AI-generated guide before treating it as complete."
            )
        )
    if report.central_thesis_source_refs:
        blocks.append(
            _para(
                [
                    _strong("Sources: "),
                    *_inlines(
                        ", ".join(
                            f"p. {page_number}"
                            for page_number in sorted(
                                {
                                    reference.page_number
                                    for reference in report.central_thesis_source_refs
                                }
                            )
                        )
                    ),
                ]
            )
        )

    if report.decision_brief is not None:
        decision = report.decision_brief
        blocks.extend(
            [
                _header(2, "Decision brief"),
                _header(3, "Decision question"),
                _para(decision.decision_question),
            ]
        )
        blocks.append(_header(3, "Recommendation"))
        blocks.extend(_lesson_blocks(decision.recommendation, external_sources))
        if decision.options:
            blocks.append(_header(3, "Options"))
            for option in decision.options:
                blocks.extend(
                    [
                        _header(4, option.title),
                        _para(option.expected_outcome),
                        _para(
                            f"Attribution: {'Agent inference' if option.attribution == 'agent_inference' else 'Book claim'}"
                        ),
                        _para(
                            [
                                _strong("Trade-offs: "),
                                *_inlines(
                                    "; ".join(option.tradeoffs) or "Not specified"
                                ),
                            ]
                        ),
                        _para(
                            [
                                _strong("Risks: "),
                                *_inlines("; ".join(option.risks) or "Not specified"),
                            ]
                        ),
                        _bullet_list(
                            [
                                f"{_source_label(item)} — “{item.quote}”"
                                for item in option.source_refs
                            ]
                        ),
                    ]
                )
                blocks.extend(
                    _external_source_blocks(
                        option.external_source_ids, external_sources
                    )
                )
        if decision.assumptions:
            blocks.extend(
                [_header(3, "Assumptions"), _bullet_list(decision.assumptions)]
            )
        if decision.risks:
            blocks.extend([_header(3, "Risks"), _bullet_list(decision.risks)])
        if decision.action_plan:
            blocks.append(_header(3, "Action plan"))
            for step in decision.action_plan:
                blocks.extend(
                    [
                        _header(4, f"Step {step.sequence}: {step.action}"),
                        _para(step.rationale),
                        _para(
                            f"Attribution: {'Agent inference' if step.attribution == 'agent_inference' else 'Book claim'}"
                        ),
                        _para(
                            [
                                _strong("Success measure: "),
                                *_inlines(step.success_measure),
                            ]
                        ),
                        _bullet_list(
                            [
                                _source_label(item) + f" — “{item.quote}”"
                                for item in step.source_refs
                            ]
                        ),
                    ]
                )
                if step.prerequisites:
                    blocks.extend(
                        [_header(5, "Prerequisites"), _bullet_list(step.prerequisites)]
                    )
                blocks.extend(
                    _external_source_blocks(step.external_source_ids, external_sources)
                )

    if report.research_context.status != "disabled":
        research = report.research_context
        blocks.extend(
            [
                _header(1, "Current context and further reading"),
                _para(
                    {
                        "unsupported_provider": "The selected search connection is not supported by this Distill MCP adapter.",
                        "unavailable": (
                            "External search was incomplete; returned sources are retained and book-grounded lessons are unaffected."
                            if research.sources
                            else "External search was unavailable; book-grounded lessons are unaffected."
                        ),
                        "no_results": "External search returned no usable sources.",
                        "complete": "External references add current context; they do not establish claims attributed to the book.",
                    }.get(
                        research.status,
                        "External research is separate from evidence quoted from the book.",
                    )
                ),
            ]
        )
        if research.chapters_considered:
            coverage = (
                f"Chapter-scoped searches covered {research.chapters_searched} of "
                f"{research.chapters_considered} chapters"
            )
            if research.chapters_skipped_by_budget:
                coverage += f"; {research.chapters_skipped_by_budget} were skipped by the search budget."
            else:
                coverage += "."
            coverage += f" Usable sources were returned for {research.chapters_with_sources} chapters."
            if research.query_limit_reached_chapters:
                coverage += f" A query limit was reached in {research.query_limit_reached_chapters} chapters."
            blocks.append(_para(coverage))
        if research.chapter_results:
            blocks.extend(
                [
                    _header(2, "Chapter-by-chapter search outcomes"),
                    _ordered_list(
                        [
                            _inlines(
                                f"{item.title} — {item.status.replace('_', ' ')}; "
                                f"{len(item.source_ids)} source(s)"
                                + (
                                    "; query limit reached"
                                    if item.query_limit_reached
                                    else ""
                                )
                                + (
                                    f"; retried {item.retry_attempts} time(s)"
                                    if item.retry_attempts
                                    else ""
                                )
                                + (f"; {item.error_type}" if item.error_type else "")
                            )
                            for item in research.chapter_results
                        ]
                    ),
                ]
            )
        global_findings = [
            finding for finding in research.findings if not finding.chapter_ids
        ]
        if global_findings:
            blocks.append(_header(2, "Research findings"))
            for finding in global_findings:
                blocks.extend(_research_finding_blocks(finding, external_sources))
        if research.sources:
            blocks.append(_header(2, "Retrieved sources"))
            for source in research.sources:
                blocks.extend(_research_source_blocks(source))

    if report.key_takeaways or report.cross_chapter_connections:
        blocks.append(_header(1, "Whole-book synthesis"))
        blocks.extend(
            _lesson_list("Key takeaways", report.key_takeaways, external_sources)
        )
        blocks.extend(
            _lesson_list(
                "Connections across chapters",
                report.cross_chapter_connections,
                external_sources,
            )
        )

    for chapter in report.chapters:
        blocks.append(_header(1, chapter.title))
        blocks.extend(
            _para(paragraph)
            for paragraph in domains.bd.distill.source.rendering.domain.chapter_overview_paragraphs(
                chapter.overview
            )
        )
        chapter_review = {
            "review_required": "Editorial review is needed for this chapter.",
            "unavailable": "Coverage check unavailable; verify this chapter before relying on it.",
        }.get(chapter.coverage_review_status)
        if chapter_review:
            blocks.append(_para(chapter_review))
        if chapter.learning_objectives:
            blocks.extend(
                [
                    _header(2, "Learning objectives"),
                    _bullet_list(
                        [item.outcome for item in chapter.learning_objectives]
                    ),
                ]
            )
        visual_placements, unplaced_visuals = (
            domains.bd.distill.source.rendering.domain.chapter_visual_placements(
                chapter
            )
        )
        visual_blocks_by_key: dict[tuple[str, int], list[dict[str, Any]]] = {}

        def chapter_visual_blocks(
            kind: str,
            visual_index: int,
            chapter=chapter,
            visual_blocks_by_key=visual_blocks_by_key,
        ) -> list[dict[str, Any]]:
            key = (kind, visual_index)
            if key in visual_blocks_by_key:
                return visual_blocks_by_key[key]
            if kind == "diagram":
                result = _diagram_blocks(chapter.diagrams[visual_index], assets)
            elif kind == "equation":
                result = _equation_blocks(chapter.equations[visual_index])
            elif kind == "chart":
                result = _chart_blocks(
                    chapter.charts[visual_index], assets, external_sources
                )
            elif kind == "timeline":
                result = _timeline_blocks(chapter.timelines[visual_index])
            elif kind == "map":
                result = _map_blocks(chapter.maps[visual_index], assets)
            else:
                figure = chapter.source_figures[visual_index]
                result = [
                    _header(3, f"Figure from page {figure.page_number}"),
                    _para(figure.caption),
                ]
                image = _add_source_figure(figure, source_figure_data, assets)
                if image is not None:
                    result.append(image)
                result.append(_para(f"Source page {figure.page_number}."))
            visual_blocks_by_key[key] = result
            return result

        if chapter.lessons:
            blocks.append(_header(2, "Lessons"))
        for lesson_index, lesson in enumerate(chapter.lessons):
            blocks.extend(_lesson_blocks(lesson, external_sources))
            for kind, visual_index in visual_placements.get(lesson_index, []):
                blocks.extend(chapter_visual_blocks(kind, visual_index))
        if unplaced_visuals:
            blocks.append(_header(2, "Additional chapter visuals"))
            for kind, visual_index in unplaced_visuals:
                blocks.extend(chapter_visual_blocks(kind, visual_index))
        if chapter.external_findings:
            blocks.append(_header(2, "Current context for this chapter"))
            for finding in chapter.external_findings:
                blocks.extend(_research_finding_blocks(finding, external_sources))
        if chapter.research_visual_findings:
            blocks.extend(
                [
                    _header(2, "Current research map"),
                    _para("Verified external findings connected to this book chapter."),
                ]
            )
            for finding in chapter.research_visual_findings:
                blocks.extend(
                    [
                        _para(
                            [
                                _strong(chapter.title),
                                *_inlines(
                                    f" — {finding.relation_to_book.replace('_', ' ')} → {finding.title}",
                                ),
                            ]
                        ),
                        _para(finding.summary),
                    ]
                )
                blocks.extend(
                    _external_source_blocks(finding.source_ids, external_sources)
                )
        chapter_search_sources = [
            source
            for source in report.research_context.sources
            if chapter.chapter_id and chapter.chapter_id in source.chapter_ids
        ]
        if chapter_search_sources:
            blocks.extend(
                [
                    _header(2, "Search results to explore"),
                    _para(
                        "Search snippets are leads; their content has not been source-verified."
                    ),
                ]
            )
            for source in chapter_search_sources:
                blocks.extend(_research_source_blocks(source))
        blocks.extend(
            _lesson_list("Open questions", chapter.open_questions, external_sources)
        )
        if chapter.practice_items:
            blocks.append(_header(2, "Practice with feedback"))
            for practice in chapter.practice_items:
                blocks.extend(
                    [
                        _header(3, practice.question),
                        _para([_strong("Answer: "), *_inlines(practice.answer)]),
                        _para([_strong("Feedback: "), *_inlines(practice.feedback)]),
                        _para(
                            f"{practice.kind.title()} · difficulty {practice.difficulty}/5"
                        ),
                    ]
                )
    if report.diagrams or report.equations or report.charts or report.maps:
        blocks.append(_header(1, "Whole-book visual references"))
        for diagram in report.diagrams:
            blocks.extend(_diagram_blocks(diagram, assets))
        for equation in report.equations:
            blocks.extend(_equation_blocks(equation))
        for chart in report.charts:
            blocks.extend(_chart_blocks(chart, assets, external_sources))
        for map_spec in report.maps:
            blocks.extend(_map_blocks(map_spec, assets))

    if report.limitation_notes:
        blocks.append(_header(1, "Limitations"))
        blocks.extend(
            _lesson_list("Limitations", report.limitation_notes, external_sources)
        )
    generated_date = datetime.fromtimestamp(report.generated_at, UTC).date().isoformat()
    document = {
        "pandoc-api-version": params.PANDOC_API_VERSION,
        "meta": {
            "title": {"t": "MetaInlines", "c": _inlines(report.title)},
            "author": {
                "t": "MetaList",
                "c": [{"t": "MetaInlines", "c": _inlines("BD Distill · COELHO Nexus")}],
            },
            "date": {"t": "MetaString", "c": generated_date},
            "lang": {"t": "MetaString", "c": "en-US"},
        },
        "blocks": blocks,
    }
    body = json.dumps(document, ensure_ascii=False, separators=(",", ":"))
    encoded_size = len(body.encode("utf-8"))
    asset_bytes = sum(len(asset.content) for asset in assets)
    if encoded_size > params.MAX_SOURCE_JSON_BYTES:
        raise ValueError("Learning Guide is too large for LaTeX rendering")
    if len(assets) > params.MAX_ASSET_COUNT or asset_bytes > params.MAX_ASSET_BYTES:
        raise ValueError("Learning Guide visual assets exceed the LaTeX render limit")
    return entities.LatexDocument(source_json=body, assets=tuple(assets))
