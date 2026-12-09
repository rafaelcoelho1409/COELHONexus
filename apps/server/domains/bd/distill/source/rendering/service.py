"""Orchestrate deterministic report formatting and downloadable formats."""

from __future__ import annotations
import domains

import hashlib
from typing import Any


async def read_source_figure_data(
    report: domains.bd.distill.ai.schemas.StudyGuideDocument,
    book_id: str,
    storage: Any,
) -> dict[str, bytes]:
    """Load bounded, integrity-checked source figures for report renderers."""
    source_figure_data: dict[str, bytes] = {}
    total_figure_bytes = 0
    max_figure_bytes = (
        domains.bd.distill.source.rendering.params.MAX_INLINE_SOURCE_FIGURE_BYTES
    )
    max_total_figure_bytes = (
        domains.bd.distill.source.rendering.params.MAX_INLINE_SOURCE_FIGURE_TOTAL_BYTES
    )
    for chapter in report.chapters:
        for figure in chapter.source_figures:
            if total_figure_bytes >= max_total_figure_bytes:
                continue
            try:
                image = await domains.bd.ingestion.source.storage.service.read_figure(
                    storage,
                    book_id,
                    figure.figure_name,
                    report.extraction_run_id,
                )
            except Exception:  # noqa: BLE001 — a missing optional source image must not fail report rendering.
                continue
            if (
                image is not None
                and image.startswith(b"\x89PNG\r\n\x1a\n")
                and len(image) <= max_figure_bytes
                and total_figure_bytes + len(image) <= max_total_figure_bytes
                and hashlib.sha256(image).hexdigest() == figure.image_sha256
            ):
                source_figure_data[figure.figure_name] = image
                total_figure_bytes += len(image)
    return source_figure_data


async def render_pdf(
    report: domains.bd.distill.ai.schemas.StudyGuideDocument,
    source_figure_data: dict[str, bytes] | None = None,
) -> bytes:
    """Build the semantic document model, then compile its LaTeX source."""
    document = domains.bd.distill.source.rendering.latex.domain.build_document(
        report, source_figure_data
    )
    return await domains.bd.distill.source.rendering.latex.service.render_pdf(document)


async def render_epub(
    report: domains.bd.distill.ai.schemas.StudyGuideDocument,
    source_figure_data: dict[str, bytes] | None = None,
) -> bytes:
    """Build the shared semantic document model, then package it as EPUB 3."""
    document = domains.bd.distill.source.rendering.latex.domain.build_document(
        report, source_figure_data
    )
    return await domains.bd.distill.source.rendering.epub.service.render_epub(document)
