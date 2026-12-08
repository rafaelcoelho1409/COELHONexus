"""Docling wrapper for PDF page extraction. Imported only when a book task starts so API startup does not load Docling or torch."""

from __future__ import annotations
from . import config, domain, entities, params

import functools
import io

from docling.backend.pypdfium2_backend import PyPdfiumDocumentBackend
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import (
    HeadingHierarchyOptions,
    PdfPipelineOptions,
)
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling_core.types.doc import (
    DocItemLabel,
    PictureItem,
    SectionHeaderItem,
    TableItem,
)
from pydantic import ValidationError


@functools.cache
def converter(*, use_pdfium_backend: bool = False):
    """Build and cache the standard PDF converter for the selected parser backend."""
    pdf_options = PdfPipelineOptions(artifacts_path=params.ARTIFACTS_PATH)
    pdf_options.do_ocr = config.DOCLING.ocr
    pdf_options.do_table_structure = config.DOCLING.table_structure
    pdf_options.generate_picture_images = config.DOCLING.figures
    pdf_options.images_scale = config.DOCLING.images_scale
    pdf_options.heading_hierarchy_options = HeadingHierarchyOptions(
        enabled=config.DOCLING.heading_hierarchy
    )
    backend = {"backend": PyPdfiumDocumentBackend} if use_pdfium_backend else {}
    return DocumentConverter(
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=pdf_options, **backend),
        }
    )


def convert_slice(
    pdf_path: str,
    first: int,
    last: int,
    *,
    use_pdfium_backend: bool = False,
) -> entities.SliceResult:
    """Extract the inclusive 1-based PDF page range. Blank pages are returned as empty pages, not omitted."""
    document = (
        converter(use_pdfium_backend=use_pdfium_backend)
        .convert(
            pdf_path,
            page_range=(first, last),
        )
        .document
    )
    headings: dict[int, list[entities.Heading]] = {}
    counts: dict[int, dict[str, int]] = {}
    figures: list[entities.Figure] = []
    figure_names: dict[int, list[str]] = {}

    for item, _ in document.iterate_items():
        provenance = getattr(item, "prov", None)
        if not provenance:
            continue
        page_no = provenance[0].page_no
        page_counts = counts.setdefault(
            page_no, {"tables": 0, "pictures": 0, "formulas": 0}
        )
        if isinstance(item, SectionHeaderItem):
            headings.setdefault(page_no, []).append(
                entities.Heading(level=item.level, text=item.text)
            )
        elif isinstance(item, TableItem):
            page_counts["tables"] += 1
        elif isinstance(item, PictureItem):
            page_counts["pictures"] += 1
            figure = _figure(
                item, document, page_no, len(figure_names.get(page_no, [])) + 1
            )
            if figure is not None:
                figures.append(figure)
                figure_names.setdefault(page_no, []).append(figure.name)
        elif getattr(item, "label", None) == DocItemLabel.FORMULA:
            page_counts["formulas"] += 1

    pages = tuple(
        entities.PageExtract(
            page_no=page_no,
            markdown=document.export_to_markdown(page_no=page_no),
            headings=tuple(headings.get(page_no, [])),
            tables=counts.get(page_no, {}).get("tables", 0),
            pictures=counts.get(page_no, {}).get("pictures", 0),
            formulas=counts.get(page_no, {}).get("formulas", 0),
            figures=tuple(figure_names.get(page_no, [])),
        )
        for page_no in sorted(document.pages)
    )
    structured = domain.strip_images(document.export_to_dict())
    return entities.SliceResult(
        pages=pages, figures=tuple(figures), structured=structured
    )


def has_invalid_form_metadata(error: BaseException) -> bool:
    """Whether a Docling failure came from non-dictionary optional PDF form metadata."""
    cause: BaseException | None = error
    while cause is not None:
        if isinstance(cause, ValidationError):
            return any(
                issue.get("loc") == ("form",) and issue.get("type") == "dict_type"
                for issue in cause.errors()
            )
        cause = cause.__cause__ or cause.__context__
    return False


def _figure(item, document, page_no: int, index: int) -> entities.Figure | None:
    """Return a page picture as PNG, or None when Docling retained no pixels."""
    image = item.get_image(document)
    if image is None:
        return None
    buffer = io.BytesIO()
    image.save(buffer, format=params.FIGURE_FORMAT)
    box = item.prov[0].bbox
    return entities.Figure(
        page_no=page_no,
        index=index,
        name=domain.figure_name(page_no, index),
        png=buffer.getvalue(),
        bbox=(box.l, box.t, box.r, box.b) if box is not None else None,
        caption=item.caption_text(document),
    )
