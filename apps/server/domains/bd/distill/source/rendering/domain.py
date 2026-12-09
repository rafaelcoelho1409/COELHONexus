"""Deterministic HTML and vector-visual generation for validated Distill reports."""

from __future__ import annotations
from . import patterns
from ... import ai

import base64
import html
import math
import re
from datetime import datetime, UTC
from typing import Any


def is_book_page_locator_bullet(value: str) -> bool:
    """Return whether a bullet item starts with a book-page locator."""
    return patterns._BOOK_PAGE_LOCATOR_BULLET_START.match(value) is not None


def remove_book_page_locator_bullets(value: str) -> str:
    """Remove bullet items that begin with a book-page locator."""
    lines: list[str] = []
    for line in value.splitlines():
        parts = re.split(r"([•‣▪◦])", line)
        if len(parts) == 1:
            if not is_book_page_locator_bullet(line):
                lines.append(line)
            continue
        retained = [parts[0]]
        for index in range(1, len(parts), 2):
            marker, part = parts[index], parts[index + 1]
            if not is_book_page_locator_bullet(part):
                retained.extend((marker, part))
        lines.append("".join(retained))
    return "\n".join(lines)


def chapter_overview_paragraphs(value: str) -> list[str]:
    """Return learner-facing overview paragraphs without duplicated lesson summaries."""
    return [
        paragraph
        for raw_paragraph in re.split(
            r"\n\s*\n", remove_book_page_locator_bullets(value).strip()
        )
        if (paragraph := raw_paragraph.strip())
        and not patterns._DUPLICATE_CHAPTER_OVERVIEW.match(paragraph)
    ]


def chapter_visual_placements(
    chapter: ai.schemas.ReportSection,
) -> tuple[dict[int, list[tuple[str, int]]], list[tuple[str, int]]]:
    """Place each chapter visual after the lesson with the strongest evidence-ID overlap."""
    visuals: list[tuple[str, int, set[str]]] = []
    for index, diagram in enumerate(chapter.diagrams):
        unit_ids = {
            unit_id
            for item in [*diagram.nodes, *diagram.edges]
            for unit_id in item.learning_unit_ids
        }
        visuals.append(("diagram", index, unit_ids))
    visuals.extend(
        ("equation", index, set(equation.learning_unit_ids))
        for index, equation in enumerate(chapter.equations)
    )
    visuals.extend(
        ("chart", index, set(chart.learning_unit_ids))
        for index, chart in enumerate(chapter.charts)
    )
    for index, timeline in enumerate(chapter.timelines):
        unit_ids = {
            unit_id for event in timeline.events for unit_id in event.learning_unit_ids
        }
        visuals.append(("timeline", index, unit_ids))
    for index, map_spec in enumerate(chapter.maps):
        unit_ids = {
            unit_id
            for feature in map_spec.geojson.features
            for unit_id in feature.properties.learning_unit_ids
        }
        visuals.append(("map", index, unit_ids))
    visuals.extend(
        ("source_figure", index, set(figure.learning_unit_ids))
        for index, figure in enumerate(chapter.source_figures)
    )

    lesson_ids = [set(lesson.learning_unit_ids) for lesson in chapter.lessons]
    placements: dict[int, list[tuple[str, int]]] = {}
    unplaced: list[tuple[str, int]] = []
    for kind, index, unit_ids in visuals:
        if not unit_ids or not lesson_ids:
            unplaced.append((kind, index))
            continue
        target, score = max(
            enumerate(len(unit_ids & ids) for ids in lesson_ids),
            key=lambda item: (item[1], item[0]),
        )
        if score == 0:
            unplaced.append((kind, index))
            continue
        placements.setdefault(target, []).append((kind, index))
    return placements, unplaced


def _escape_report_text(value: Any) -> str:
    return html.escape(remove_book_page_locator_bullets(str(value)))


def _svg_number(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def chart_svg(chart: ai.schemas.ChartSpec, identifier: str) -> str:
    if chart.chart_type == "table":
        return ""
    numeric_rows = [
        (row, row.values.get(chart.x_field))
        for row in chart.dataset.rows
        if any(
            isinstance(row.values.get(field), (int, float)) for field in chart.y_fields
        )
    ]
    if not numeric_rows:
        return ""

    width, height = 760, 360
    left, right, top, bottom = 72, 24, 30, 90
    plot_width, plot_height = width - left - right, height - top - bottom
    values = [
        float(row.values[field])
        for row, _ in numeric_rows
        for field in chart.y_fields
        if isinstance(row.values.get(field), (int, float))
        and not isinstance(row.values.get(field), bool)
    ]
    if not values:
        return ""
    minimum, maximum = min(0.0, min(values)), max(0.0, max(values))
    if minimum == maximum:
        maximum = minimum + 1
    y = lambda value: top + (maximum - value) * plot_height / (maximum - minimum)
    baseline = y(0.0)
    colors = ("#245b91", "#9c4c16", "#32734d", "#7c4b8e")
    parts = [
        (
            f'<svg class="report-chart" viewBox="0 0 {width} {height}" role="img" '
            f'aria-labelledby="{identifier}-title {identifier}-description">'
        ),
        f'<title id="{identifier}-title">{_escape_report_text(chart.title)}</title>',
        f'<desc id="{identifier}-description">{_escape_report_text(chart.accessible_description)}</desc>',
    ]
    for tick in range(5):
        tick_value = minimum + (maximum - minimum) * tick / 4
        tick_y = y(tick_value)
        parts.append(
            f'<line x1="{left}" y1="{_svg_number(tick_y)}" x2="{width - right}" '
            f'y2="{_svg_number(tick_y)}" stroke="#d1d5db" />'
            f'<text x="{left - 10}" y="{_svg_number(tick_y + 4)}" text-anchor="end" '
            f'font-size="12">{_escape_report_text(_svg_number(tick_value))}</text>'
        )
    parts.append(
        f'<line x1="{left}" y1="{_svg_number(baseline)}" x2="{width - right}" '
        f'y2="{_svg_number(baseline)}" stroke="#374151" />'
    )
    if chart.chart_type == "bar":
        slot = plot_width / len(numeric_rows)
        bar_width = min(44.0, slot * 0.72 / max(1, len(chart.y_fields)))
        for row_index, (row, x_value) in enumerate(numeric_rows):
            center = left + slot * (row_index + 0.5)
            label = "" if x_value is None else str(x_value)
            parts.append(
                f'<text x="{_svg_number(center)}" y="{height - bottom + 20}" text-anchor="middle" '
                f'font-size="11"><title>{_escape_report_text(label)}</title>{_escape_report_text(label[:18])}</text>'
            )
            for series_index, field in enumerate(chart.y_fields):
                value = row.values.get(field)
                if not isinstance(value, (int, float)) or isinstance(value, bool):
                    continue
                bar_x = (
                    center
                    + (series_index - (len(chart.y_fields) - 1) / 2) * bar_width
                    - bar_width / 2
                )
                bar_y = min(y(float(value)), baseline)
                bar_height = max(1.0, abs(baseline - y(float(value))))
                parts.append(
                    f'<rect x="{_svg_number(bar_x)}" y="{_svg_number(bar_y)}" '
                    f'width="{_svg_number(bar_width)}" height="{_svg_number(bar_height)}" '
                    f'fill="{colors[series_index % len(colors)]}"><title>{_escape_report_text(field)}: '
                    f"{_escape_report_text(str(value))}</title></rect>"
                )
    else:
        x_column = next(
            column for column in chart.dataset.columns if column.name == chart.x_field
        )
        raw_x = [value for _, value in numeric_rows]
        numeric_x = x_column.value_type == "number" and all(
            isinstance(value, (int, float)) and not isinstance(value, bool)
            for value in raw_x
        )
        if numeric_x:
            x_values = [float(value) for value in raw_x]
            x_min, x_max = min(x_values), max(x_values)
            if x_min == x_max:
                x_min, x_max = x_min - 1, x_max + 1
            x_positions = [
                left + (value - x_min) * plot_width / (x_max - x_min)
                for value in x_values
            ]
        else:
            x_positions = [
                left + plot_width * (index + 0.5) / len(numeric_rows)
                for index in range(len(numeric_rows))
            ]
        for series_index, field in enumerate(chart.y_fields):
            points = []
            for (row, x_value), x_position in zip(
                numeric_rows, x_positions, strict=True
            ):
                value = row.values.get(field)
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    points.append((x_position, y(float(value)), x_value, value))
            color = colors[series_index % len(colors)]
            if chart.chart_type == "line" and len(points) > 1:
                coords = " ".join(
                    f"{_svg_number(x_pos)},{_svg_number(y_pos)}"
                    for x_pos, y_pos, _, _ in points
                )
                parts.append(
                    f'<polyline points="{coords}" fill="none" stroke="{color}" stroke-width="3" />'
                )
            for x_pos, y_pos, x_value, value in points:
                parts.append(
                    f'<circle cx="{_svg_number(x_pos)}" cy="{_svg_number(y_pos)}" r="5" fill="{color}">'
                    f"<title>{_escape_report_text(str(x_value))}, "
                    f"{_escape_report_text(field)}: {_escape_report_text(str(value))}</title></circle>"
                )
            if not numeric_x:
                for index, x_value in enumerate(raw_x):
                    if series_index == 0:
                        label = "" if x_value is None else str(x_value)
                        parts.append(
                            f'<text x="{_svg_number(x_positions[index])}" y="{height - bottom + 20}" '
                            f'text-anchor="middle" font-size="11"><title>{_escape_report_text(label)}</title>'
                            f"{_escape_report_text(label[:18])}</text>"
                        )
    for index, field in enumerate(chart.y_fields):
        x_pos = left + index * min(190, plot_width / max(1, len(chart.y_fields)))
        parts.append(
            f'<rect x="{_svg_number(x_pos)}" y="{height - 25}" width="10" height="10" '
            f'fill="{colors[index % len(colors)]}" /><text x="{_svg_number(x_pos + 15)}" '
            f'y="{height - 16}" font-size="12">{_escape_report_text(field)}</text>'
        )
    parts.append("</svg>")
    return "".join(parts)


def _geojson_positions(value: Any) -> list[tuple[float, float]]:
    if isinstance(value, (list, tuple)):
        if len(value) == 2 and all(
            isinstance(item, (int, float)) and not isinstance(item, bool)
            for item in value
        ):
            return [(float(value[0]), float(value[1]))]
        return [position for item in value for position in _geojson_positions(item)]
    return []


def map_svg(map_spec: ai.schemas.GeoMapSpec, identifier: str) -> str:
    features = map_spec.geojson.features
    positions = [
        position
        for feature in features
        for position in _geojson_positions(feature.geometry.coordinates)
    ]
    if not positions:
        return ""

    width, height, padding = 760, 420, 28
    min_longitude = min(longitude for longitude, _ in positions)
    max_longitude = max(longitude for longitude, _ in positions)
    min_latitude = min(latitude for _, latitude in positions)
    max_latitude = max(latitude for _, latitude in positions)
    longitude_span = max(max_longitude - min_longitude, 1e-6)
    latitude_span = max(max_latitude - min_latitude, 1e-6)
    scale = min(
        (width - 2 * padding) / longitude_span, (height - 2 * padding) / latitude_span
    )
    offset_x = (width - longitude_span * scale) / 2
    offset_y = (height - latitude_span * scale) / 2

    def project(position: tuple[float, float]) -> tuple[float, float]:
        longitude, latitude = position
        return (
            offset_x + (longitude - min_longitude) * scale,
            offset_y + (max_latitude - latitude) * scale,
        )

    def line_path(coordinates: list[tuple[float, float]], close: bool = False) -> str:
        projected = [project(position) for position in coordinates]
        if not projected:
            return ""
        commands = [f"M {_svg_number(projected[0][0])} {_svg_number(projected[0][1])}"]
        commands.extend(
            f"L {_svg_number(x)} {_svg_number(y)}" for x, y in projected[1:]
        )
        if close:
            commands.append("Z")
        return " ".join(commands)

    colors = ("#245b91", "#9c4c16", "#32734d", "#7c4b8e", "#8b3447")
    parts = [
        (
            f'<svg class="report-map" viewBox="0 0 {width} {height}" role="img" '
            f'aria-labelledby="{identifier}-title {identifier}-description">'
        ),
        f'<title id="{identifier}-title">{_escape_report_text(map_spec.title)}</title>',
        f'<desc id="{identifier}-description">{_escape_report_text(map_spec.accessible_description)}</desc>',
        (
            f'<rect x="{padding}" y="{padding}" width="{width - 2 * padding}" '
            f'height="{height - 2 * padding}" fill="none" stroke="#9ca3af" />'
        ),
    ]
    for feature_index, feature in enumerate(features):
        color = colors[feature_index % len(colors)]
        geometry = feature.geometry
        kind = geometry.type
        coordinates = geometry.coordinates
        if kind == "Point":
            x, y = project(coordinates)
            parts.append(
                f'<circle cx="{_svg_number(x)}" cy="{_svg_number(y)}" r="7" fill="{color}">'
                f"<title>{_escape_report_text(feature.properties.label)} · "
                f"{coordinates[0]}, {coordinates[1]}</title></circle>"
            )
        elif kind == "MultiPoint":
            for longitude, latitude in coordinates:
                x, y = project((longitude, latitude))
                parts.append(
                    f'<circle cx="{_svg_number(x)}" cy="{_svg_number(y)}" r="6" fill="{color}">'
                    f"<title>{_escape_report_text(feature.properties.label)} · {longitude}, {latitude}</title></circle>"
                )
        elif kind == "LineString":
            parts.append(
                f'<path d="{line_path(coordinates)}" fill="none" stroke="{color}" '
                f'stroke-width="3"><title>{_escape_report_text(feature.properties.label)}</title></path>'
            )
        elif kind == "MultiLineString":
            for line in coordinates:
                parts.append(
                    f'<path d="{line_path(line)}" fill="none" stroke="{color}" '
                    f'stroke-width="3"><title>{_escape_report_text(feature.properties.label)}</title></path>'
                )
        elif kind == "Polygon":
            path = " ".join(line_path(ring, close=True) for ring in coordinates)
            parts.append(
                f'<path d="{path}" fill="{color}" fill-opacity="0.2" stroke="{color}" '
                f'stroke-width="2" fill-rule="evenodd">'
                f"<title>{_escape_report_text(feature.properties.label)}</title></path>"
            )
        else:
            for polygon in coordinates:
                path = " ".join(line_path(ring, close=True) for ring in polygon)
                parts.append(
                    f'<path d="{path}" fill="{color}" fill-opacity="0.2" stroke="{color}" '
                    f'stroke-width="2" fill-rule="evenodd">'
                    f"<title>{_escape_report_text(feature.properties.label)}</title></path>"
                )
    parts.append(
        f'<text x="{width / 2}" y="{height - 6}" text-anchor="middle" font-size="12">'
        "Longitude · source-coordinate schematic</text></svg>"
    )
    return "".join(parts)


def _diagram_label_lines(value: str, maximum: int = 24) -> list[str]:
    words = value.split()
    lines: list[str] = []
    current = ""
    for word in words:
        pieces = [
            word[index : index + maximum] for index in range(0, len(word), maximum)
        ]
        for piece in pieces:
            candidate = f"{current} {piece}".strip()
            if current and len(candidate) > maximum:
                lines.append(current)
                current = piece
            else:
                current = candidate
    if current:
        lines.append(current)
    return lines or [""]


def _diagram_layers(diagram: ai.schemas.DiagramSpec) -> list[list[str]]:
    """Lay out directed concepts by dependency depth, keeping siblings together."""
    node_order = {node.node_id: index for index, node in enumerate(diagram.nodes)}
    incoming = {node.node_id: set() for node in diagram.nodes}
    outgoing = {node.node_id: set() for node in diagram.nodes}
    for edge in diagram.edges:
        if edge.source_id in node_order and edge.target_id in node_order:
            outgoing[edge.source_id].add(edge.target_id)
            incoming[edge.target_id].add(edge.source_id)

    indegree = {node_id: len(sources) for node_id, sources in incoming.items()}
    ready = sorted(
        (node_id for node_id, count in indegree.items() if count == 0),
        key=node_order.__getitem__,
    )
    ranks = {node_id: 0 for node_id in ready}
    visited: list[str] = []
    while ready:
        node_id = ready.pop(0)
        visited.append(node_id)
        for target_id in sorted(outgoing[node_id], key=node_order.__getitem__):
            ranks[target_id] = max(ranks.get(target_id, 0), ranks[node_id] + 1)
            indegree[target_id] -= 1
            if indegree[target_id] == 0:
                ready.append(target_id)
                ready.sort(key=node_order.__getitem__)

    if len(visited) != len(diagram.nodes):
        # Preserve a readable deterministic sequence if a proposed diagram has a cycle.
        return [[node.node_id] for node in diagram.nodes]

    grouped: dict[int, list[str]] = {}
    for node_id in visited:
        grouped.setdefault(ranks[node_id], []).append(node_id)
    layers = [grouped[rank] for rank in sorted(grouped)]
    horizontal_positions: dict[str, float] = {}
    for layer in layers:
        if layer and incoming[layer[0]]:
            layer.sort(
                key=lambda node_id: (
                    sum(horizontal_positions[parent] for parent in incoming[node_id])
                    / max(1, len(incoming[node_id])),
                    node_order[node_id],
                )
            )
        for index, node_id in enumerate(layer):
            horizontal_positions[node_id] = float(index)
    return layers


def _diagram_edge_anchor(
    center: tuple[float, float],
    toward: tuple[float, float],
    *,
    half_width: float,
    half_height: float,
) -> tuple[float, float]:
    dx, dy = toward[0] - center[0], toward[1] - center[1]
    if dx == 0 and dy == 0:
        return center
    scale_x = half_width / abs(dx) if dx else float("inf")
    scale_y = half_height / abs(dy) if dy else float("inf")
    scale = min(scale_x, scale_y)
    return center[0] + dx * scale, center[1] + dy * scale


def _diagram_relation_label(relation: str) -> str:
    return {
        "sequence": "then",
        "example_of": "example of",
        "leads_to": "leads to",
        "part_of": "part of",
        "precedes": "precedes",
        "feedback": "feeds back",
        "increases": "increases",
        "decreases": "decreases",
    }.get(relation, relation.replace("_", " "))


def _diagram_node_shape(
    node: ai.schemas.DiagramNode,
    *,
    left: float,
    top: float,
    center_x: float,
    center_y: float,
    width: float,
    height: float,
    fill: str,
    stroke: str,
) -> str:
    if node.kind == "decision":
        points = (
            f"{_svg_number(center_x)},{_svg_number(top)} "
            f"{_svg_number(left + width)},{_svg_number(center_y)} "
            f"{_svg_number(center_x)},{_svg_number(top + height)} "
            f"{_svg_number(left)},{_svg_number(center_y)}"
        )
        return f'<polygon points="{points}" fill="{fill}" stroke="{stroke}" stroke-width="1.5" />'
    if node.kind == "category":
        inset = 18
        points = (
            f"{_svg_number(left + inset)},{_svg_number(top)} "
            f"{_svg_number(left + width - inset)},{_svg_number(top)} "
            f"{_svg_number(left + width)},{_svg_number(center_y)} "
            f"{_svg_number(left + width - inset)},{_svg_number(top + height)} "
            f"{_svg_number(left + inset)},{_svg_number(top + height)} "
            f"{_svg_number(left)},{_svg_number(center_y)}"
        )
        return f'<polygon points="{points}" fill="{fill}" stroke="{stroke}" stroke-width="1.5" />'
    if node.kind == "example":
        return (
            f'<ellipse cx="{_svg_number(center_x)}" cy="{_svg_number(center_y)}" '
            f'rx="{_svg_number(width / 2)}" ry="{_svg_number(height / 2)}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="1.5" />'
        )
    rx = (
        height / 2
        if node.kind in {"start", "end"}
        else 7
        if node.kind == "process"
        else 11
    )
    return (
        f'<rect x="{_svg_number(left)}" y="{_svg_number(top)}" width="{_svg_number(width)}" '
        f'height="{_svg_number(height)}" rx="{_svg_number(rx)}" fill="{fill}" '
        f'stroke="{stroke}" stroke-width="1.5" />'
    )


def diagram_svg(diagram: ai.schemas.DiagramSpec, identifier: str) -> str:
    node_width = 208
    node_height = max(
        78,
        max(len(_diagram_label_lines(node.label)) for node in diagram.nodes) * 16 + 24,
    )
    horizontal_gap, vertical_gap, padding = 54, 70, 42
    layers = _diagram_layers(diagram)
    widest_layer = max(map(len, layers), default=1)
    positions: dict[str, tuple[float, float]] = {}
    orientation = "vertical"
    layout_center: tuple[float, float] | None = None
    if diagram.diagram_type == "feedback_loop":
        node_count = max(2, len(diagram.nodes))
        radius = max(
            190.0,
            (node_width + 30) / (2 * math.sin(math.pi / node_count)),
        )
        width = 2 * (radius + node_width / 2 + padding)
        height = 2 * (radius + node_height / 2 + padding)
        center_x, center_y = width / 2, height / 2
        layout_center = (center_x, center_y)
        for index, node in enumerate(diagram.nodes):
            angle = -math.pi / 2 + index * 2 * math.pi / node_count
            positions[node.node_id] = (
                center_x + radius * math.cos(angle),
                center_y + radius * math.sin(angle),
            )
        orientation = "radial"
    elif diagram.diagram_type in {"process_flow", "causal_chain"}:
        orientation = "horizontal"
        width = max(
            760,
            padding * 2
            + len(layers) * node_width
            + max(0, len(layers) - 1) * horizontal_gap,
        )
        height = (
            padding * 2
            + widest_layer * node_height
            + max(0, widest_layer - 1) * vertical_gap
        )
        for layer_index, layer in enumerate(layers):
            layer_height = (
                len(layer) * node_height + max(0, len(layer) - 1) * vertical_gap
            )
            start_y = (height - layer_height) / 2 + node_height / 2
            center_x = (
                padding + node_width / 2 + layer_index * (node_width + horizontal_gap)
            )
            for node_index, node_id in enumerate(layer):
                positions[node_id] = (
                    center_x,
                    start_y + node_index * (node_height + vertical_gap),
                )
    else:
        width = max(
            760,
            padding * 2
            + widest_layer * node_width
            + max(0, widest_layer - 1) * horizontal_gap,
        )
        height = (
            padding * 2
            + len(layers) * node_height
            + max(0, len(layers) - 1) * vertical_gap
        )
        for layer_index, layer in enumerate(layers):
            layer_width = (
                len(layer) * node_width + max(0, len(layer) - 1) * horizontal_gap
            )
            start_x = (width - layer_width) / 2 + node_width / 2
            center_y = (
                padding + node_height / 2 + layer_index * (node_height + vertical_gap)
            )
            for node_index, node_id in enumerate(layer):
                positions[node_id] = (
                    start_x + node_index * (node_width + horizontal_gap),
                    center_y,
                )
    parts = [
        (
            f'<svg class="report-diagram" viewBox="0 0 {width} {height}" role="img" '
            f'aria-labelledby="{identifier}-title {identifier}-description">'
        ),
        f'<title id="{identifier}-title">{_escape_report_text(diagram.title)}</title>',
        f'<desc id="{identifier}-description">{_escape_report_text(diagram.accessible_description)}</desc>',
        (
            f'<defs><marker id="{identifier}-arrow" markerWidth="8" markerHeight="8" refX="7" '
            'refY="3" orient="auto"><path d="M0,0 L0,6 L8,3 z" fill="#4b5563" /></marker></defs>'
        ),
    ]
    for edge in diagram.edges:
        source_center = positions[edge.source_id]
        target_center = positions[edge.target_id]
        source_x, source_y = source_center
        _target_x, _target_y = target_center
        if edge.source_id == edge.target_id:
            x1, y1 = source_x + node_width * 0.32, source_y - node_height * 0.42
            x2, y2 = source_x + node_width * 0.32, source_y + node_height * 0.42
            control_x = source_x + node_width
            path = (
                f"M {_svg_number(x1)} {_svg_number(y1)} C {_svg_number(control_x)} "
                f"{_svg_number(source_y - node_height)}, {_svg_number(control_x)} "
                f"{_svg_number(source_y + node_height)}, {_svg_number(x2)} {_svg_number(y2)}"
            )
        else:
            x1, y1 = _diagram_edge_anchor(
                source_center,
                target_center,
                half_width=node_width / 2,
                half_height=node_height / 2,
            )
            x2, y2 = _diagram_edge_anchor(
                target_center,
                source_center,
                half_width=node_width / 2,
                half_height=node_height / 2,
            )
            if orientation == "horizontal":
                control_x = (x1 + x2) / 2
                path = (
                    f"M {_svg_number(x1)} {_svg_number(y1)} C {_svg_number(control_x)} "
                    f"{_svg_number(y1)}, {_svg_number(control_x)} {_svg_number(y2)}, "
                    f"{_svg_number(x2)} {_svg_number(y2)}"
                )
            elif orientation == "radial" and layout_center is not None:
                mid_x, mid_y = (x1 + x2) / 2, (y1 + y2) / 2
                radial_x, radial_y = mid_x - layout_center[0], mid_y - layout_center[1]
                radial_length = max(math.hypot(radial_x, radial_y), 1.0)
                control_x = mid_x + radial_x / radial_length * 36
                control_y = mid_y + radial_y / radial_length * 36
                path = (
                    f"M {_svg_number(x1)} {_svg_number(y1)} Q {_svg_number(control_x)} "
                    f"{_svg_number(control_y)} {_svg_number(x2)} {_svg_number(y2)}"
                )
            else:
                control_y = (y1 + y2) / 2
                path = (
                    f"M {_svg_number(x1)} {_svg_number(y1)} C {_svg_number(x1)} "
                    f"{_svg_number(control_y)}, {_svg_number(x2)} {_svg_number(control_y)}, "
                    f"{_svg_number(x2)} {_svg_number(y2)}"
                )
        relation = _diagram_relation_label(edge.relation)
        label_x, label_y = (x1 + x2) / 2, (y1 + y2) / 2
        label_width = max(42, len(relation) * 6 + 12)
        source_label = next(
            node.label for node in diagram.nodes if node.node_id == edge.source_id
        )
        target_label = next(
            node.label for node in diagram.nodes if node.node_id == edge.target_id
        )
        parts.append(
            f'<path d="{path}" fill="none" stroke="#64748b" stroke-width="1.7" '
            f'marker-end="url(#{identifier}-arrow)"><title>'
            f"{_escape_report_text(source_label)} — {_escape_report_text(relation)} — "
            f"{_escape_report_text(target_label)}</title></path>"
            f'<rect x="{_svg_number(label_x - label_width / 2)}" y="{_svg_number(label_y - 17)}" '
            f'width="{_svg_number(label_width)}" height="17" rx="8" fill="#ffffff" />'
            f'<text x="{_svg_number(label_x)}" y="{_svg_number(label_y - 5)}" '
            f'text-anchor="middle" font-size="10" fill="#334155">{_escape_report_text(relation)}</text>'
        )
    for node in diagram.nodes:
        center_x, center_y = positions[node.node_id]
        left_x, top_y = center_x - node_width / 2, center_y - node_height / 2
        label_lines = _diagram_label_lines(node.label)
        first_line_y = center_y - (len(label_lines) - 1) * 8
        fill = "#eff6ff" if node.attribution == "book" else "#f5f3ff"
        stroke = "#456b91" if node.attribution == "book" else "#7655a2"
        shape = _diagram_node_shape(
            node,
            left=left_x,
            top=top_y,
            center_x=center_x,
            center_y=center_y,
            width=node_width,
            height=node_height,
            fill=fill,
            stroke=stroke,
        )
        parts.append(
            f'<g role="group" aria-label="{_escape_report_text(node.kind)}: {_escape_report_text(node.label)}">'
            f"<title>{_escape_report_text(node.label)}</title>{shape}"
            f'<text x="{_svg_number(center_x)}" y="{_svg_number(first_line_y)}" text-anchor="middle" '
            f'font-size="13" fill="#1e293b">'
            + "".join(
                f'<tspan x="{_svg_number(center_x)}" dy="{0 if index == 0 else 16}">'
                f"{_escape_report_text(line)}</tspan>"
                for index, line in enumerate(label_lines)
            )
            + "</text></g>"
        )
    parts.append("</svg>")
    return "".join(parts)


def render_html(
    report: ai.schemas.StudyGuideDocument,
    source_figure_data: dict[str, bytes] | None = None,
) -> str:
    """Render a static, script-free Learning Guide from the validated report model."""
    escape = _escape_report_text

    def source_links(source_refs: list[ai.schemas.SourceRef]) -> str:
        return " ".join(
            f'<a href="/api/v1/bd/ingestion/{escape(report.book_id)}/agentic/runs/{escape(ref.ingestion_ai_run_id)}/pages/{ref.page_number}">p. {ref.page_number}</a>'
            for ref in source_refs
        )

    external_sources_by_id = {
        source.source_id: source for source in report.research_context.sources
    }

    def external_source_links(source_ids: list[str]) -> str:
        return " ".join(
            '<a rel="noreferrer" href="'
            + escape(external_sources_by_id[source_id].url)
            + '">'
            + escape(external_sources_by_id[source_id].title)
            + "</a>"
            for source_id in dict.fromkeys(source_ids)
            if source_id in external_sources_by_id
        )

    def research_finding_html(finding: ai.schemas.ResearchFinding) -> str:
        return (
            "<article><h4>"
            + escape(finding.title)
            + "</h4><p>"
            + escape(finding.summary)
            + "</p><p><strong>Relation to the book:</strong> "
            + escape(finding.relevance_to_book)
            + " <em>("
            + escape(finding.relation_to_book)
            + ")</em></p>"
            + (
                "<details><summary>Verified source passages</summary><ul>"
                + "".join(
                    "<li><q>"
                    + escape(item.quote)
                    + "</q> — "
                    + external_source_links([item.source_id])
                    + (" · " + escape(item.locator) if item.locator else "")
                    + "</li>"
                    for item in finding.evidence_quotes
                )
                + "</ul></details>"
                if finding.evidence_quotes
                else ""
            )
            + '<p class="sources">External sources: '
            + external_source_links(finding.source_ids)
            + "</p></article>"
        )

    def research_visual_map_html(chapter: ai.schemas.ReportSection) -> str:
        if not chapter.research_visual_findings:
            return ""
        rows = "".join(
            '<li class="research-map__item"><span class="research-map__chapter">'
            + escape(chapter.title)
            + '</span><span class="research-map__relation">'
            + escape(finding.relation_to_book.replace("_", " "))
            + " →</span><article><h4>"
            + escape(finding.title)
            + "</h4><p>"
            + escape(finding.summary)
            + '</p><p class="sources">Verified sources: '
            + external_source_links(finding.source_ids)
            + "</p></article></li>"
            for finding in chapter.research_visual_findings
        )
        return (
            '<figure class="research-map"><figcaption><strong>Current research map</strong></figcaption>'
            + '<p class="notice">Verified external findings connected to this book chapter.</p><ol>'
            + rows
            + "</ol></figure>"
        )

    def source_figure_html(item: ai.schemas.ReportSourceFigure) -> str:
        figure_url = (
            "/api/v1/bd/ingestion/"
            + escape(report.book_id)
            + "/figures/"
            + escape(item.figure_name)
            + "?extraction_id="
            + escape(report.extraction_run_id)
            + "&amp;sha256="
            + escape(item.image_sha256)
        )
        image_data = (
            source_figure_data.get(item.figure_name)
            if source_figure_data is not None
            else None
        )
        image_url = (
            "data:image/png;base64," + base64.b64encode(image_data).decode("ascii")
            if image_data is not None
            else figure_url
        )
        image = (
            '<a href="'
            + figure_url
            + '"><img src="'
            + image_url
            + '" alt="'
            + escape("Book figure: " + item.caption)
            + '"></a>'
            if image_url is not None
            else ""
        )
        return (
            '<figure class="source-figure">'
            + image
            + "<figcaption>"
            + escape(item.caption)
            + ' — <a href="/api/v1/bd/ingestion/'
            + escape(report.book_id)
            + "/agentic/runs/"
            + escape(report.ingestion_ai_run_id)
            + "/pages/"
            + str(item.page_number)
            + '">source page '
            + str(item.page_number)
            + "</a> · "
            + source_links(item.source_refs)
            + "</figcaption></figure>"
        )

    def lesson_html(lesson: ai.schemas.ReportLesson) -> str:
        return (
            "<article><h4>"
            + escape(lesson.title)
            + "</h4><p>"
            + escape(lesson.explanation).replace("\n", "<br>")
            + "</p>"
            + (
                "<p>External sources: "
                + external_source_links(lesson.external_source_ids)
                + "</p>"
                if lesson.external_source_ids
                else ""
            )
            + "</article>"
        )

    def evidence_links(evidence) -> str:
        return " ".join(
            f'<a href="/api/v1/bd/ingestion/{escape(report.book_id)}/agentic/runs/{escape(report.ingestion_ai_run_id)}/pages/{item.page_number}">p. {item.page_number}</a>'
            for item in evidence
        )

    def chart_row_evidence(row: ai.schemas.DatasetRow) -> str:
        book_links = evidence_links(row.evidence)
        external_quotes = "".join(
            "<li><q>"
            + escape(item.quote)
            + "</q> — "
            + external_source_links([item.source_id])
            + (" · " + escape(item.locator) if item.locator else "")
            + "</li>"
            for item in row.external_evidence
        )
        external_details = (
            "<details><summary>Verified external evidence</summary><ul>"
            + external_quotes
            + "</ul></details>"
            if external_quotes
            else ""
        )
        return book_links + external_details

    def map_html(map_spec: ai.schemas.GeoMapSpec, identifier: str) -> str:
        features = "".join(
            "<li><strong>"
            + escape(feature.properties.label)
            + "</strong>"
            + (
                " — " + escape(feature.properties.description)
                if feature.properties.description
                else ""
            )
            + (
                " <em>(agent inference)</em>"
                if feature.properties.attribution == "agent_inference"
                else ""
            )
            + ' <span class="sources">'
            + evidence_links(feature.properties.evidence)
            + "</span>"
            + "<details><summary>Evidence</summary><ul>"
            + "".join(
                "<li>" + escape(quote.quote) + " — " + evidence_links([quote]) + "</li>"
                for quote in feature.properties.evidence
            )
            + "</ul></details></li>"
            for feature in map_spec.geojson.features
        )
        return (
            '<article class="report-map-container"><h3>'
            + escape(map_spec.title)
            + "</h3><p>"
            + escape(map_spec.accessible_description)
            + '</p><p class="sources">Schematic map drawn from source coordinates; no basemap or inferred locations.</p>'
            + map_svg(map_spec, identifier)
            + "<ul>"
            + features
            + "</ul></article>"
        )

    chapters: list[str] = []
    for index, chapter in enumerate(report.chapters, start=1):
        chapter_external_findings = "".join(
            research_finding_html(finding) for finding in chapter.external_findings
        )
        chapter_research_visual_map = research_visual_map_html(chapter)
        chapter_search_sources = [
            source
            for source in report.research_context.sources
            if chapter.chapter_id and chapter.chapter_id in source.chapter_ids
        ]
        chapter_search_results = "".join(
            '<li><article><h4><a href="'
            + escape(source.url)
            + '">'
            + escape(source.title)
            + "</a></h4><p>"
            + escape(source.snippet)
            + '</p><p class="sources">'
            + escape(source.publisher or source.provider_id)
            + (
                " · Published: " + escape(source.published_at)
                if source.published_at
                else ""
            )
            + "</p></article></li>"
            for source in chapter_search_sources
        )
        objectives = "".join(
            "<li><strong>" + escape(item.outcome) + "</strong></li>"
            for item in chapter.learning_objectives
        )
        practice_items = "".join(
            '<article class="practice-item"><h4>'
            + escape(item.question)
            + '</h4><p class="notice">'
            + escape(item.kind)
            + " · difficulty "
            + str(item.difficulty)
            + '</p><p class="sources">'
            + source_links(item.source_refs)
            + '</p><details class="practice-answer"><summary>Reveal answer and feedback</summary>'
            + "<p><strong>Answer:</strong> "
            + escape(item.answer)
            + "</p><p><strong>Feedback:</strong> "
            + escape(item.feedback)
            + "</p></details></article>"
            for item in chapter.practice_items
        )
        coverage_review = {
            "review_required": "Editorial review is needed for this chapter.",
            "unavailable": "Coverage check unavailable; verify this chapter before relying on it.",
        }.get(chapter.coverage_review_status)
        questions = "".join(
            "<li><strong>"
            + escape(item.title)
            + "</strong>: "
            + escape(item.explanation)
            + (
                " <em>(agent inference)</em>"
                if item.attribution == "agent_inference"
                else ""
            )
            + "</li>"
            for item in chapter.open_questions
        )
        diagram_html = [
            "<article><h3>"
            + escape(diagram.title)
            + "</h3><p>"
            + escape(diagram.accessible_description)
            + "</p>"
            + diagram_svg(diagram, f"diagram-{index}-{diagram_index}")
            + "</article>"
            for diagram_index, diagram in enumerate(chapter.diagrams, start=1)
        ]
        equation_html = [
            "<article><h3>"
            + escape(equation.title)
            + "</h3><pre>"
            + escape(equation.latex)
            + "</pre><p>"
            + escape(equation.explanation)
            + (
                " <strong>(agent inference)</strong>"
                if equation.attribution == "agent_inference"
                else ""
            )
            + '</p><p class="sources">Evidence: '
            + evidence_links(equation.evidence)
            + "</p></article>"
            for equation in chapter.equations
        ]
        chart_html = [
            "<figure><figcaption><strong>"
            + escape(chart.title)
            + "</strong><p>"
            + escape(chart.caption)
            + "</p><p>"
            + escape(chart.accessible_description)
            + "</p></figcaption>"
            + (
                '<p class="notice">Current external data; not evidence for claims attributed to the book.</p>'
                if chart.external_source_ids
                else ""
            )
            + chart_svg(chart, f"chart-{index}-{chart_index}")
            + "<table><thead><tr>"
            + "".join(
                '<th scope="col">'
                + escape(column.name + (f" ({column.unit})" if column.unit else ""))
                + "</th>"
                for column in chart.dataset.columns
            )
            + '<th scope="col">Sources</th></tr></thead><tbody>'
            + "".join(
                "<tr>"
                + "".join(
                    "<td>" + escape(str(row.values.get(column.name, ""))) + "</td>"
                    for column in chart.dataset.columns
                )
                + '<td class="sources">'
                + chart_row_evidence(row)
                + "</td></tr>"
                for row in chart.dataset.rows
            )
            + '</tbody></table><p class="sources">'
            + escape(chart.dataset.title)
            + (
                " · Transformations: "
                + escape("; ".join(chart.dataset.transformations))
                if chart.dataset.transformations
                else ""
            )
            + (
                " · External sources: "
                + external_source_links(chart.external_source_ids)
                if chart.external_source_ids
                else ""
            )
            + "</p></figure>"
            for chart_index, chart in enumerate(chapter.charts, start=1)
        ]
        timeline_html = [
            '<article class="timeline"><h3>'
            + escape(timeline.title)
            + "</h3><p>"
            + escape(timeline.accessible_description)
            + "</p><ol>"
            + "".join(
                "<li><strong>"
                + escape(event.date_or_order)
                + " · "
                + escape(event.label)
                + "</strong>: "
                + escape(event.description)
                + (
                    " <em>(agent inference)</em>"
                    if event.attribution == "agent_inference"
                    else ""
                )
                + ' <span class="sources">'
                + source_links(event.source_refs)
                + "</span></li>"
                for event in timeline.events
            )
            + "</ol></article>"
            for timeline in chapter.timelines
        ]
        map_html_items = [
            map_html(map_spec, f"map-{index}-{map_index}")
            for map_index, map_spec in enumerate(chapter.maps, start=1)
        ]
        source_figure_html_items = [
            source_figure_html(item) for item in chapter.source_figures
        ]
        visual_html = {
            "diagram": diagram_html,
            "equation": equation_html,
            "chart": chart_html,
            "timeline": timeline_html,
            "map": map_html_items,
            "source_figure": source_figure_html_items,
        }
        visual_placements, unplaced_visuals = chapter_visual_placements(chapter)
        placed_visuals: set[tuple[str, int]] = set()
        lesson_content = []
        for lesson_index, lesson in enumerate(chapter.lessons):
            lesson_content.append(lesson_html(lesson))
            for kind, visual_index in visual_placements.get(lesson_index, []):
                lesson_content.append(visual_html[kind][visual_index])
                placed_visuals.add((kind, visual_index))
        lessons = "".join(lesson_content)
        additional_visual_html = [
            visual_html[kind][visual_index]
            for kind, visual_index in unplaced_visuals
            if (kind, visual_index) not in placed_visuals
        ]
        additional_visuals = (
            "<h3>Additional chapter visuals</h3>" + "".join(additional_visual_html)
            if additional_visual_html
            else ""
        )
        overview = "".join(
            "<p>" + escape(paragraph).replace("\n", "<br>") + "</p>"
            for paragraph in chapter_overview_paragraphs(chapter.overview)
        )
        chapters.append(
            f'<section id="chapter-{index}"><h2>{escape(chapter.title)}</h2>'
            + overview
            + (
                f'<p class="notice">{escape(coverage_review)}</p>'
                if coverage_review
                else ""
            )
            + (
                "<h3>Learning objectives</h3><ul>" + objectives + "</ul>"
                if objectives
                else ""
            )
            + lessons
            + chapter_research_visual_map
            + (
                "<h3>Current context for this chapter</h3>" + chapter_external_findings
                if chapter_external_findings
                else ""
            )
            + (
                '<h3>Search results to explore</h3><p class="notice">Search snippets are leads; their content has not been source-verified.</p><ul>'
                + chapter_search_results
                + "</ul>"
                if chapter_search_results
                else ""
            )
            + additional_visuals
            + (
                "<h3>Practice with feedback</h3>" + practice_items
                if practice_items
                else ""
            )
            + f"<h3>Recall questions</h3><ol>{questions}</ol></section>"
        )
    takeaways = "".join(
        "<li>" + lesson_html(lesson) + "</li>" for lesson in report.key_takeaways
    )
    connections = "".join(
        "<li>" + lesson_html(lesson) + "</li>"
        for lesson in report.cross_chapter_connections
    )
    limitations = "".join(
        "<li>" + lesson_html(item) + "</li>" for item in report.limitation_notes
    )
    report_diagrams = "".join(
        "<article><h3>"
        + escape(diagram.title)
        + "</h3><p>"
        + escape(diagram.accessible_description)
        + "</p>"
        + diagram_svg(diagram, f"book-diagram-{index}")
        + "<ul>"
        + "".join(
            "<li>"
            + ("Agent inference: " if node.attribution == "agent_inference" else "")
            + escape(node.label)
            + ' <span class="sources">'
            + evidence_links(node.evidence)
            + "</span></li>"
            for node in diagram.nodes
        )
        + "</ul><ol>"
        + "".join(
            "<li>"
            + escape(
                next(
                    (
                        node.label
                        for node in diagram.nodes
                        if node.node_id == edge.source_id
                    ),
                    edge.source_id,
                )
            )
            + " — "
            + escape(edge.relation.replace("_", " "))
            + " → "
            + escape(
                next(
                    (
                        node.label
                        for node in diagram.nodes
                        if node.node_id == edge.target_id
                    ),
                    edge.target_id,
                )
            )
            + (" (agent inference)" if edge.attribution == "agent_inference" else "")
            + ' <span class="sources">'
            + evidence_links(edge.evidence)
            + "</span></li>"
            for edge in diagram.edges
        )
        + "</ol></article>"
        for index, diagram in enumerate(report.diagrams, start=1)
    )
    report_equations = "".join(
        "<article><h3>"
        + escape(equation.title)
        + "</h3><pre>"
        + escape(equation.latex)
        + "</pre><p>"
        + escape(equation.explanation)
        + (
            " <strong>(agent inference)</strong>"
            if equation.attribution == "agent_inference"
            else ""
        )
        + '</p><p class="sources">Evidence: '
        + evidence_links(equation.evidence)
        + "</p></article>"
        for equation in report.equations
    )
    report_charts = "".join(
        "<figure><figcaption><strong>"
        + escape(chart.title)
        + "</strong><p>"
        + escape(chart.caption)
        + "</p><p>"
        + escape(chart.accessible_description)
        + "</p></figcaption>"
        + (
            '<p class="notice">Current external data; not evidence for claims attributed to the book.</p>'
            if chart.external_source_ids
            else ""
        )
        + chart_svg(chart, f"book-chart-{index}")
        + "<table><thead><tr>"
        + "".join(
            '<th scope="col">'
            + escape(column.name + (f" ({column.unit})" if column.unit else ""))
            + "</th>"
            for column in chart.dataset.columns
        )
        + '<th scope="col">Sources</th></tr></thead><tbody>'
        + "".join(
            "<tr>"
            + "".join(
                "<td>" + escape(str(row.values.get(column.name, ""))) + "</td>"
                for column in chart.dataset.columns
            )
            + '<td class="sources">'
            + chart_row_evidence(row)
            + "</td></tr>"
            for row in chart.dataset.rows
        )
        + '</tbody></table><p class="sources">'
        + escape(chart.dataset.title)
        + (
            " · Transformations: " + escape("; ".join(chart.dataset.transformations))
            if chart.dataset.transformations
            else ""
        )
        + (
            " · External sources: " + external_source_links(chart.external_source_ids)
            if chart.external_source_ids
            else ""
        )
        + "</p></figure>"
        for index, chart in enumerate(report.charts, start=1)
    )
    report_maps = "".join(
        map_html(map_spec, f"book-map-{index}")
        for index, map_spec in enumerate(report.maps, start=1)
    )
    decision_brief_html = ""
    if report.decision_brief is not None:
        decision = report.decision_brief
        options = "".join(
            "<article><h3>"
            + escape(option.title)
            + "</h3><p>"
            + escape(option.expected_outcome)
            + (
                " <em>(agent inference)</em>"
                if option.attribution == "agent_inference"
                else ""
            )
            + "</p><p>Trade-offs: "
            + escape("; ".join(option.tradeoffs) or "Not specified")
            + "</p><p>Risks: "
            + escape("; ".join(option.risks) or "Not specified")
            + '</p><p class="sources">'
            + source_links(option.source_refs)
            + (
                " · External sources: "
                + external_source_links(option.external_source_ids)
                if option.external_source_ids
                else ""
            )
            + "</p></article>"
            for option in decision.options
        )
        actions = "".join(
            "<li><strong>"
            + escape(step.action)
            + "</strong> — "
            + escape(step.rationale)
            + " <span>Success measure: "
            + escape(step.success_measure)
            + "</span>"
            + (
                " <em>(agent inference)</em>"
                if step.attribution == "agent_inference"
                else ""
            )
            + ' <span class="sources">'
            + source_links(step.source_refs)
            + (
                " · External sources: "
                + external_source_links(step.external_source_ids)
                if step.external_source_ids
                else ""
            )
            + "</span></li>"
            for step in decision.action_plan
        )
        decision_brief_html = (
            '<section id="decision-brief"><h2>Decision brief</h2><p><strong>Decision question:</strong> '
            + escape(decision.decision_question)
            + "</p>"
            + lesson_html(decision.recommendation)
            + ("<h3>Options</h3>" + options if options else "")
            + (
                "<h3>Assumptions</h3><ul>"
                + "".join(
                    "<li>" + escape(item) + "</li>" for item in decision.assumptions
                )
                + "</ul>"
                if decision.assumptions
                else ""
            )
            + (
                "<h3>Risks</h3><ul>"
                + "".join("<li>" + escape(item) + "</li>" for item in decision.risks)
                + "</ul>"
                if decision.risks
                else ""
            )
            + ("<h3>Action plan</h3><ol>" + actions + "</ol>" if actions else "")
            + "</section>"
        )
    research = report.research_context
    research_items = "".join(
        '<li><article><h3><a href="'
        + escape(source.url)
        + '">'
        + escape(source.title)
        + "</a></h3><p>"
        + escape(source.snippet)
        + '</p><p class="sources">'
        + escape(source.publisher or source.provider_id)
        + (
            " · Published: " + escape(source.published_at)
            if source.published_at
            else ""
        )
        + " · Accessed: "
        + datetime.fromtimestamp(source.accessed_at, UTC).date().isoformat()
        + (
            " · Full text read: "
            + datetime.fromtimestamp(source.full_text_accessed_at, UTC)
            .date()
            .isoformat()
            if source.full_text_accessed_at
            else ""
        )
        + " · Query: "
        + escape(source.query)
        + "</p></article></li>"
        for source in research.sources
    )
    research_findings = "".join(
        research_finding_html(finding)
        for finding in research.findings
        if not finding.chapter_ids
    )
    chapter_search_results = "".join(
        "<li><strong>"
        + escape(item.title)
        + "</strong> — "
        + escape(item.status.replace("_", " "))
        + ", "
        + str(len(item.source_ids))
        + " source(s)"
        + (" · Query limit reached" if item.query_limit_reached else "")
        + (f" · Retried {item.retry_attempts} time(s)" if item.retry_attempts else "")
        + (" · " + escape(item.error_type) if item.error_type else "")
        + (
            "<details><summary>Search query</summary><p>"
            + escape(item.query)
            + "</p></details>"
            if item.query
            else "<p>No search query was generated.</p>"
        )
        + "</li>"
        for item in research.chapter_results
    )
    research_context_html = ""
    if research.status != "disabled":
        if research.status == "unsupported_provider":
            research_note = "The selected search connection is not supported by this Distill MCP adapter."
        elif research.status == "unavailable":
            research_note = (
                "External search was incomplete; returned sources are retained and the source-grounded guide is unaffected."
                if research.sources
                else "External search was unavailable; the source-grounded guide is unaffected."
            )
        elif research.status == "no_results":
            research_note = "External search returned no usable sources."
        else:
            research_note = "External references are for current context and are not evidence for book-derived claims."
        research_context_html = (
            '<section id="research-context"><h2>Current context and further reading</h2><p>'
            + escape(research_note)
            + "</p>"
            + (
                '<p class="notice">Chapter-scoped searches: '
                + str(research.chapters_searched)
                + " of "
                + str(research.chapters_considered)
                + " chapters"
                + "; usable sources in "
                + str(research.chapters_with_sources)
                + " chapters"
                + (
                    "; query limit reached in "
                    + str(research.query_limit_reached_chapters)
                    + " chapters"
                    if research.query_limit_reached_chapters
                    else ""
                )
                + (
                    "; "
                    + str(research.chapters_skipped_by_budget)
                    + " skipped by the search budget."
                    if research.chapters_skipped_by_budget
                    else "."
                )
                + "</p>"
                if research.chapters_considered
                else ""
            )
            + (
                "<details><summary>Chapter-by-chapter search outcomes</summary><ul>"
                + chapter_search_results
                + "</ul></details>"
                if chapter_search_results
                else ""
            )
            + (
                "<h3>External context</h3>" + research_findings
                if research_findings
                else ""
            )
            + (
                "<h3>Retrieved sources</h3><ul>" + research_items + "</ul>"
                if research_items
                else ""
            )
            + "</section>"
        )
    contents = "".join(
        f'<li><a href="#chapter-{index}">{escape(chapter.title)}</a></li>'
        for index, chapter in enumerate(report.chapters, start=1)
    )
    review = "This guide is an AI-generated learning aid; review it before relying on it as a complete account."
    if not report.review_required:
        review = (
            "Chapter coverage checks passed. Review learning outcomes for your needs."
        )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{escape(report.title)} — Learning Guide</title><style>"
        "body{font:17px/1.65 system-ui,sans-serif;max-width:900px;margin:2rem auto;padding:0 1rem;color:#202124}"
        "h1,h2,h3,h4{line-height:1.25}section,article{margin:2rem 0}article{border-left:3px solid #8b8b8b;padding-left:1rem}"
        ".sources,.notice{font-size:.9rem;color:#555}a{color:#154f88}li{margin:.6rem 0}"
        "svg{display:block;width:100%;height:auto}table{border-collapse:collapse;width:100%;table-layout:fixed;"
        "overflow-wrap:anywhere;font-size:.9rem}"
        ".source-figure{margin:1.5rem 0}"
        ".research-map{border:1px solid #aaa;padding:.75rem 1rem}.research-map__item{display:grid;"
        "grid-template-columns:minmax(8rem,1fr) auto minmax(14rem,2fr);align-items:center;gap:.75rem;"
        "border-top:1px solid #ccc;padding:.5rem 0}.research-map__chapter{font-weight:600}"
        ".research-map__relation{font-size:.9rem;color:#555}.research-map article{margin:.25rem 0}"
        ".source-figure img{display:block;max-width:100%;height:auto;margin:auto}"
        "th,td{border:1px solid #aaa;padding:.35rem;text-align:left;vertical-align:top}"
        "@page{size:A4;margin:18mm}"
        "@media print{body{max-width:none;margin:0;font-size:11pt}a{color:inherit;text-decoration:none}"
        "h1,h2{break-after:avoid}figure,article{break-inside:avoid}section{break-before:auto}"
        ".practice-answer{display:block}.practice-answer>summary{display:none}.practice-answer:not([open])>*:not(summary){display:block}"
        ".report-actions{display:none}}"
        "</style></head><body>"
        f'<header><h1>{escape(report.title)}</h1><p class="notice">{escape(review)}</p>'
        '<p class="report-actions"><a href="report.pdf">Download PDF</a> · '
        '<a href="report.epub">Download EPUB</a></p>'
        f"<p>Pages selected: {report.selected_page_count} / {report.source_page_count}. "
        f'Run: {escape(report.distill_run_id)}</p></header><nav aria-label="Learning Guide contents"><h2>Contents</h2><ol>'
        '<li><a href="#central-thesis">Central thesis</a></li>'
        + (
            '<li><a href="#decision-brief">Decision brief</a></li>'
            if report.decision_brief is not None
            else ""
        )
        + (
            '<li><a href="#research-context">Current context and further reading</a></li>'
            if research.status != "disabled"
            else ""
        )
        + '<li><a href="#key-takeaways">Key takeaways</a></li>'
        '<li><a href="#chapter-connections">Connections across chapters</a></li>'
        f'{contents}<li><a href="#limitations">Limitations</a></li>'
        "</ol></nav><main>"
        f'<section id="central-thesis"><h2>Central thesis</h2><p>{"<strong>Agent inference:</strong> " if report.central_thesis_attribution == "agent_inference" else ""}'
        f"{escape(report.central_thesis)}</p>"
        f'<p class="sources">Sources: {source_links(report.central_thesis_source_refs)}</p></section>'
        + decision_brief_html
        + research_context_html
        + f'<section id="key-takeaways"><h2>Key takeaways</h2><ul>{takeaways}</ul></section>'
        f'<section id="chapter-connections"><h2>Connections across chapters</h2><ul>{connections}</ul></section>'
        f"{''.join(chapters)}"
        + (
            f"<section><h2>Whole-book diagrams</h2>{report_diagrams}</section>"
            if report_diagrams
            else ""
        )
        + (
            f"<section><h2>Whole-book equations</h2>{report_equations}</section>"
            if report_equations
            else ""
        )
        + (
            f"<section><h2>Whole-book charts</h2>{report_charts}</section>"
            if report_charts
            else ""
        )
        + (
            f"<section><h2>Whole-book maps</h2>{report_maps}</section>"
            if report_maps
            else ""
        )
        + f'<section id="limitations"><h2>Limitations</h2><ul>{limitations}</ul></section>'
        + "</main></body></html>"
    )
