"""Reads a PDF's page count or EPUB metadata and outline. This module stays out of the package's eager `__init__` chain so API requests that do
not extract books do not load the PDF reader; the book task imports it when extraction begins."""
from __future__ import annotations
from . import domain, entities

import posixpath
import re
from urllib.parse import unquote, urlsplit
import zipfile
from xml.etree import ElementTree

import pypdfium2 as pdfium


def inspect_pdf(pdf_path: str) -> entities.PdfInfo:
    """Blocking (opens the file): run it in a thread from async code."""
    pdf = pdfium.PdfDocument(pdf_path)
    try:
        n_pages = len(pdf)
        rows = []
        for bookmark in pdf.get_toc():
            rows.append((bookmark.level, _bookmark_title(bookmark), _bookmark_page_index(bookmark)))
        title = " ".join(str((pdf.get_metadata_dict() or {}).get("Title", "")).split())
    finally:
        pdf.close()
    outline = domain.normalize(domain.entries_from_rows(rows), n_pages)
    return entities.PdfInfo(n_pages = n_pages, title = title, outline = tuple(outline))


def _bookmark_title(bookmark) -> str:
    get_title = getattr(bookmark, "get_title", None)
    return get_title() if callable(get_title) else bookmark.title


def _bookmark_page_index(bookmark) -> int | None:
    get_dest = getattr(bookmark, "get_dest", None)
    if not callable(get_dest):
        return bookmark.page_index
    destination = get_dest()
    return destination.get_index() if destination is not None else None


def inspect_epub(epub_path: str) -> entities.EpubInfo:
    """Read the package title from the EPUB container without extracting archive members to disk."""
    try:
        with zipfile.ZipFile(epub_path) as archive:
            if len(archive.filelist) > 1000:
                raise ValueError("the EPUB contains too many archive members")
            if _read_member(archive, "mimetype", 64) != b"application/epub+zip":
                raise ValueError("the EPUB mimetype marker is missing")
            container = ElementTree.fromstring(_read_member(archive, "META-INF/container.xml", 1024 * 1024))
            rootfiles = [element for element in container.iter() if _local_name(element.tag) == "rootfile"]
            package_path = next(
                (element.attrib.get("full-path", "") for element in rootfiles if element.attrib.get("full-path")),
                "",
            )
            normalized_path = posixpath.normpath(package_path)
            if not package_path or normalized_path.startswith(("/", "../")) or normalized_path == "..":
                raise ValueError("the EPUB package path is invalid")
            package = ElementTree.fromstring(_read_member(archive, normalized_path, 10 * 1024 * 1024))
            metadata = next((element for element in package if _local_name(element.tag) == "metadata"), None)
            spine = next((element for element in package if _local_name(element.tag) == "spine"), None)
            manifest = next((element for element in package if _local_name(element.tag) == "manifest"), None)
            if metadata is None or spine is None or not any(_local_name(element.tag) == "itemref" for element in spine):
                raise ValueError("the EPUB package has no metadata or reading order")
            if manifest is None:
                raise ValueError("the EPUB package has no resource manifest")
            title = next(
                (" ".join((element.text or "").split()) for element in metadata.iter() if _local_name(element.tag) == "title" and (element.text or "").strip()),
                "",
            )
            items = {
                element.attrib["id"]: element.attrib
                for element in manifest
                if _local_name(element.tag) == "item" and element.attrib.get("id")
            }
            package_dir = posixpath.dirname(normalized_path)
            navigation, navigation_source = _epub_navigation(archive, package_dir, items, spine)
            return entities.EpubInfo(
                title = title,
                navigation = tuple(navigation),
                navigation_source = navigation_source,
            )
    except (EOFError, KeyError, OSError, RuntimeError, ElementTree.ParseError, zipfile.BadZipFile) as error:
        raise ValueError(f"cannot read EPUB package metadata: {error}") from error


def _read_member(archive: zipfile.ZipFile, name: str, max_bytes: int) -> bytes:
    info = archive.getinfo(name)
    if info.file_size > max_bytes:
        raise ValueError(f"EPUB member {name!r} exceeds the metadata size limit")
    with archive.open(info) as member:
        data = member.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError(f"EPUB member {name!r} exceeds the metadata size limit")
    return data


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _epub_navigation(
    archive: zipfile.ZipFile,
    package_dir: str,
    items: dict[str, dict[str, str]],
    spine: ElementTree.Element,
) -> tuple[list[entities.EpubNavigationEntry], str]:
    """Read the EPUB 3 navigation document, falling back to the EPUB 2 NCX."""
    nav_item = next(
        (
            item for item in items.values()
            if "nav" in item.get("properties", "").split() and item.get("href")
        ),
        None,
    )
    if nav_item is not None:
        try:
            nav_path = _resolve_epub_member(package_dir, nav_item["href"])
            root = ElementTree.fromstring(_read_member(archive, nav_path, 10 * 1024 * 1024))
            nav_elements = [element for element in root.iter() if _local_name(element.tag) == "nav"]
            toc = next(
                (
                    element for element in nav_elements
                    if any(
                        _local_name(attribute) == "type" and "toc" in value.split()
                        for attribute, value in element.attrib.items()
                    )
                    or element.attrib.get("role") == "doc-toc"
                ),
                nav_elements[0] if nav_elements else None,
            )
            if toc is not None:
                entries = _navigation_list(toc, posixpath.dirname(nav_path), nav_path)
                if entries:
                    return _with_target_headings(archive, entries), "epub3_nav"
        except (KeyError, OSError, RuntimeError, ValueError, ElementTree.ParseError):
            pass

    toc_id = spine.attrib.get("toc")
    ncx_item = items.get(toc_id or "")
    if ncx_item is None or not ncx_item.get("href"):
        return [], "missing"
    try:
        ncx_path = _resolve_epub_member(package_dir, ncx_item["href"])
        root = ElementTree.fromstring(_read_member(archive, ncx_path, 10 * 1024 * 1024))
    except (KeyError, OSError, RuntimeError, ValueError, ElementTree.ParseError):
        return [], "missing"
    entries: list[entities.EpubNavigationEntry] = []

    ncx_dir = posixpath.dirname(ncx_path)

    def add_points(parent: ElementTree.Element, level: int) -> None:
        for point in parent:
            if _local_name(point.tag) != "navPoint":
                continue
            label_element = next(
                (child for child in point.iter() if _local_name(child.tag) == "text"),
                None,
            )
            content = next(
                (child for child in point if _local_name(child.tag) == "content"),
                None,
            )
            title = _element_text(label_element) if label_element is not None else ""
            target = content.attrib.get("src", "") if content is not None else ""
            if title and target:
                try:
                    resolved_target = _resolve_epub_member(ncx_dir, target, ncx_path)
                except ValueError:
                    resolved_target = ""
                if resolved_target:
                    entries.append(entities.EpubNavigationEntry(
                        level = min(level, 8),
                        title = title[:300],
                        target = resolved_target,
                    ))
            add_points(point, level + 1)

    nav_map = next((element for element in root.iter() if _local_name(element.tag) == "navMap"), None)
    if nav_map is not None:
        add_points(nav_map, 1)
    navigation = _with_target_headings(archive, entries[:20_000])
    return navigation, "epub2_ncx" if navigation else "missing"


def _navigation_list(
    nav: ElementTree.Element,
    nav_dir: str,
    nav_path: str,
) -> list[entities.EpubNavigationEntry]:
    entries: list[entities.EpubNavigationEntry] = []

    def walk_list(ordered_list: ElementTree.Element, level: int) -> None:
        for list_item in ordered_list:
            if _local_name(list_item.tag) != "li":
                continue
            link = next(
                (child for child in list_item if _local_name(child.tag) in {"a", "span"}),
                None,
            )
            if link is not None:
                title = _element_text(link)
                href = link.attrib.get("href", "")
                if title and href:
                    try:
                        resolved_target = _resolve_epub_member(nav_dir, href, nav_path)
                    except ValueError:
                        resolved_target = ""
                    if resolved_target:
                        entries.append(entities.EpubNavigationEntry(
                            level = min(level, 8),
                            title = title[:300],
                            target = resolved_target,
                        ))
            for child in list_item:
                if _local_name(child.tag) == "ol":
                    walk_list(child, level + 1)

    for child in nav:
        if _local_name(child.tag) == "ol":
            walk_list(child, 1)
    return entries[:20_000]


def _element_text(element: ElementTree.Element) -> str:
    return " ".join(" ".join(element.itertext()).split())


def _with_target_headings(
    archive: zipfile.ZipFile,
    entries: list[entities.EpubNavigationEntry],
) -> list[entities.EpubNavigationEntry]:
    roots: dict[str, ElementTree.Element | None] = {}
    enriched = []
    for entry in entries:
        target_path, _, fragment = entry.target.partition("#")
        if not target_path or not fragment:
            enriched.append(entry)
            continue
        if target_path not in roots:
            try:
                roots[target_path] = ElementTree.fromstring(
                    _read_member(archive, target_path, 10 * 1024 * 1024),
                )
            except (KeyError, OSError, RuntimeError, ValueError, ElementTree.ParseError):
                roots[target_path] = None
        root = roots[target_path]
        if root is None:
            enriched.append(entry)
            continue
        target_element = next(
            (
                element for element in root.iter()
                if any(
                    _local_name(attribute) in {"id", "name"} and value == fragment
                    for attribute, value in element.attrib.items()
                )
            ),
            None,
        )
        if target_element is None:
            enriched.append(entry)
            continue
        heading = next(
            (
                element for element in target_element.iter()
                if re.fullmatch(r"h[1-6]", _local_name(element.tag), re.IGNORECASE)
            ),
            target_element,
        )
        enriched.append(entities.EpubNavigationEntry(
            level = entry.level,
            title = entry.title,
            target = entry.target,
            target_heading = _element_text(heading)[:300],
        ))
    return enriched


def _resolve_epub_member(base: str, href: str, current_document: str | None = None) -> str:
    split = urlsplit(href)
    if split.scheme or split.netloc or "\\" in split.path:
        raise ValueError("the EPUB navigation target is invalid")
    path = (
        current_document
        if not split.path and current_document is not None
        else posixpath.normpath(posixpath.join(base, unquote(split.path)))
    )
    if path.startswith("/") or path == ".." or path.startswith("../"):
        raise ValueError("the EPUB navigation target escapes the archive")
    fragment = unquote(split.fragment)
    return f"{path}#{fragment}" if fragment else path
