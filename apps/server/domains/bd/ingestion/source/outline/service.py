"""Reads a PDF's page count, title and bookmarks before page extraction."""

from __future__ import annotations
from . import domain, entities

import pypdfium2 as pdfium


def inspect_pdf(pdf_path: str) -> entities.PdfInfo:
    """Blocking (opens the file): run it in a thread from async code."""
    pdf = pdfium.PdfDocument(pdf_path)
    try:
        n_pages = len(pdf)
        rows = []
        for bookmark in pdf.get_toc():
            rows.append(
                (
                    bookmark.level,
                    _bookmark_title(bookmark),
                    _bookmark_page_index(bookmark),
                )
            )
        title = " ".join(str((pdf.get_metadata_dict() or {}).get("Title", "")).split())
    finally:
        pdf.close()
    outline = domain.normalize(domain.entries_from_rows(rows), n_pages)
    return entities.PdfInfo(n_pages=n_pages, title=title, outline=tuple(outline))


def _bookmark_title(bookmark) -> str:
    get_title = getattr(bookmark, "get_title", None)
    return get_title() if callable(get_title) else bookmark.title


def _bookmark_page_index(bookmark) -> int | None:
    get_dest = getattr(bookmark, "get_dest", None)
    if not callable(get_dest):
        return bookmark.page_index
    destination = get_dest()
    return destination.get_index() if destination is not None else None
