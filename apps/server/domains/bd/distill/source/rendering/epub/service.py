"""Build and validate reflowable EPUB 3 Learning Guide artifacts with Pandoc."""

from __future__ import annotations
import domains
from . import params, versions

import asyncio
import contextlib
import hashlib
import json
import os
import posixpath
import signal
import tempfile
import xml.etree.ElementTree as ElementTree
import zipfile
from pathlib import Path


def _epub_source(
    document: domains.bd.distill.source.rendering.latex.entities.LatexDocument,
) -> bytes:
    source = json.loads(document.source_json)
    svg_targets = {
        f"assets/{asset.filename.removesuffix('.svg')}.pdf": f"assets/{asset.filename}"
        for asset in document.assets
        if asset.filename.endswith(".svg")
    }

    def rewrite_images(value: object) -> None:
        if isinstance(value, list):
            for item in value:
                rewrite_images(item)
            return
        if not isinstance(value, dict):
            return
        if value.get("t") == "Image":
            image = value.get("c")
            if (
                isinstance(image, list)
                and len(image) >= 3
                and isinstance(image[2], list)
                and image[2]
                and isinstance(image[2][0], str)
            ):
                image[2][0] = svg_targets.get(image[2][0], image[2][0])
        for item in value.values():
            rewrite_images(item)

    rewrite_images(source)
    return json.dumps(source, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )


def _write_assets(
    document: domains.bd.distill.source.rendering.latex.entities.LatexDocument,
    asset_directory: Path,
) -> None:
    latex_params = domains.bd.distill.source.rendering.latex.params
    if len(document.assets) > latex_params.MAX_ASSET_COUNT:
        raise ValueError("the report contains too many visual assets")
    total_bytes = 0
    vector_asset_count = 0
    asset_directory.mkdir()
    for asset in document.assets:
        if not domains.bd.distill.source.rendering.latex.patterns._ASSET_NAME_RE.fullmatch(
            asset.filename
        ):
            raise ValueError("the report contains an invalid visual asset name")
        expected_media_type = "image/svg+xml" if asset.filename.endswith(".svg") else "image/png"
        if asset.media_type != expected_media_type:
            raise ValueError(
                "the report contains a visual asset with an invalid media type"
            )
        vector_asset_count += asset.filename.endswith(".svg")
        if vector_asset_count > latex_params.MAX_VECTOR_ASSET_COUNT:
            raise ValueError("the report contains too many vector assets")
        total_bytes += len(asset.content)
        if total_bytes > latex_params.MAX_ASSET_BYTES:
            raise ValueError("the report visual assets exceed the EPUB render limit")
        (asset_directory / asset.filename).write_bytes(asset.content)


async def _capture_pandoc_version() -> str:
    try:
        process = await asyncio.create_subprocess_exec(
            "pandoc",
            "--version",
            env={"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8"},
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            start_new_session=True,
        )
    except FileNotFoundError as error:
        raise RuntimeError("the EPUB renderer is unavailable") from error
    try:
        output, _ = await asyncio.wait_for(
            process.communicate(), timeout=params.VERSION_PROBE_TIMEOUT_SECONDS
        )
    except TimeoutError as error:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        await process.communicate()
        raise RuntimeError("the EPUB renderer version check timed out") from error
    except asyncio.CancelledError:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        with contextlib.suppress(Exception):
            await asyncio.shield(process.communicate())
        raise
    if (
        process.returncode != 0
        or not output
        or len(output) > params.MAX_VERSION_OUTPUT_BYTES
    ):
        raise RuntimeError("the EPUB renderer version check failed")
    return output.decode("utf-8", errors="replace").strip()


async def renderer_version() -> str:
    """Fingerprint the EPUB formatter and Pandoc version for artifact caching."""
    pandoc_version = await _capture_pandoc_version()
    digest = hashlib.sha256(
        f"{versions.EPUB_RENDERER_VERSION}\n{pandoc_version}".encode("utf-8")
    ).hexdigest()[:16]
    return f"{versions.EPUB_RENDERER_VERSION}-{digest}"


async def _run_pandoc(
    *, working_directory: Path, environment: dict[str, str]
) -> None:
    try:
        process = await asyncio.create_subprocess_exec(
            "pandoc",
            "--from=json",
            "--to=epub3",
            "--standalone",
            "--toc",
            "--toc-depth=2",
            "--split-level=1",
            "--resource-path=.",
            "--output=report.epub",
            "report.json",
            cwd=working_directory,
            env=environment,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
            start_new_session=True,
        )
    except FileNotFoundError as error:
        raise RuntimeError("the Pandoc EPUB renderer is unavailable") from error
    try:
        await asyncio.wait_for(
            process.wait(), timeout=params.PROCESS_TIMEOUT_SECONDS
        )
    except TimeoutError as error:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        await process.wait()
        raise RuntimeError("the EPUB render process exceeded its time limit") from error
    except asyncio.CancelledError:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        with contextlib.suppress(Exception):
            await asyncio.shield(process.wait())
        raise
    if process.returncode != 0:
        raise RuntimeError("Pandoc failed to render the Learning Guide EPUB")


def _validate_package(epub_path: Path) -> None:
    container_namespace = "urn:oasis:names:tc:opendocument:xmlns:container"
    package_namespace = "http://www.idpf.org/2007/opf"
    try:
        with zipfile.ZipFile(epub_path) as package:
            entries = package.infolist()
            names = {entry.filename for entry in entries}
            if (
                not entries
                or entries[0].filename != "mimetype"
                or entries[0].compress_type != zipfile.ZIP_STORED
                or package.read("mimetype") != b"application/epub+zip"
                or "META-INF/container.xml" not in names
            ):
                raise RuntimeError("Pandoc returned an invalid EPUB container")
            if any(
                name.startswith("/") or ".." in name.split("/") for name in names
            ):
                raise RuntimeError("Pandoc returned an unsafe EPUB resource path")

            container = ElementTree.fromstring(package.read("META-INF/container.xml"))
            rootfile = container.find(
                f"{{{container_namespace}}}rootfiles/{{{container_namespace}}}rootfile"
            )
            package_path = rootfile.get("full-path") if rootfile is not None else None
            if not package_path or package_path not in names:
                raise RuntimeError(
                    "Pandoc returned an EPUB without its package document"
                )
            opf = ElementTree.fromstring(package.read(package_path))
            manifest = opf.find(f"{{{package_namespace}}}manifest")
            spine = opf.find(f"{{{package_namespace}}}spine")
            nav = (
                next(
                    (
                        item
                        for item in manifest
                        if "nav" in item.get("properties", "").split()
                    ),
                    None,
                )
                if manifest is not None
                else None
            )
            nav_href = nav.get("href") if nav is not None else None
            nav_path = (
                posixpath.normpath(
                    posixpath.join(posixpath.dirname(package_path), nav_href)
                )
                if nav_href
                else None
            )
            if not nav_path or nav_path not in names or spine is None or not list(spine):
                raise RuntimeError(
                    "Pandoc returned an EPUB without navigation or reading order"
                )
    except (KeyError, OSError, ElementTree.ParseError, zipfile.BadZipFile) as error:
        raise RuntimeError("Pandoc returned a malformed EPUB package") from error


async def _render_epub(
    document: domains.bd.distill.source.rendering.latex.entities.LatexDocument,
) -> bytes:
    source = _epub_source(document)
    if (
        not source
        or len(source)
        > domains.bd.distill.source.rendering.latex.params.MAX_SOURCE_JSON_BYTES
    ):
        raise ValueError(
            "the Learning Guide source is empty or exceeds the EPUB render limit"
        )

    with tempfile.TemporaryDirectory(prefix="bd-distill-epub-") as temporary_directory:
        work = Path(temporary_directory)
        _write_assets(document, work / "assets")
        (work / "report.json").write_bytes(source)
        environment = {
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
            "TMPDIR": str(work),
        }
        await _run_pandoc(working_directory=work, environment=environment)

        epub_path = work / "report.epub"
        if (
            not epub_path.is_file()
            or epub_path.stat().st_size
            > domains.bd.distill.source.rendering.params.MAX_EPUB_BYTES
        ):
            raise RuntimeError("Pandoc did not produce a valid EPUB artifact")
        _validate_package(epub_path)
        return epub_path.read_bytes()


async def render_epub(
    document: domains.bd.distill.source.rendering.latex.entities.LatexDocument,
) -> bytes:
    """Render a reflowable EPUB 3 package with navigation and embedded report assets."""
    try:
        async with asyncio.timeout(params.TOTAL_RENDER_TIMEOUT_SECONDS):
            return await _render_epub(document)
    except TimeoutError as error:
        raise RuntimeError(
            "the Learning Guide exceeded the total EPUB render time limit"
        ) from error
