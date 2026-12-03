from __future__ import annotations

import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace

import domains


class OutlineStructureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.outline = domains.bd.ingestion.source.outline
        self.extract = domains.bd.ingestion.source.extract

    def test_epub_toc_chapter_targets_drive_sections_instead_of_repeated_heading_level(self) -> None:
        markdown = """# The Book

## Strategy 1: Know the Terrain
### First detail
### Second detail
## Strategy 2: Choose the Moment
### Third detail
## Strategy 3: Shape the Outcome
### Fourth detail
"""
        navigation = tuple(
            SimpleNamespace(level = 1, title = title, target_heading = title)
            for title in (
                "Strategy 1: Know the Terrain",
                "Strategy 2: Choose the Moment",
                "Strategy 3: Shape the Outcome",
            )
        )

        pages = self.extract.domain.epub_sections(markdown, navigation)

        self.assertEqual(len(pages), 3)
        self.assertIn("First detail", pages[0].markdown)
        self.assertNotIn("Strategy 2: Choose the Moment", pages[0].markdown)
        self.assertIn("Strategy 3: Shape the Outcome", pages[2].markdown)

    def test_epub_navigation_parser_reads_epub3_fragment_target_and_heading(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            epub_path = Path(directory) / "book.epub"
            self._write_epub3(epub_path)

            info = self.outline.service.inspect_epub(str(epub_path))

        self.assertEqual(info.navigation_source, "epub3_nav")
        self.assertEqual(info.navigation[0].target, "OPS/text/chapter.xhtml#strategy-1")
        self.assertEqual(info.navigation[0].target_heading, "Strategy 1: Know the Terrain")

    def test_epub_navigation_parser_falls_back_to_epub2_ncx(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            epub_path = Path(directory) / "book.epub"
            self._write_epub2(epub_path)

            info = self.outline.service.inspect_epub(str(epub_path))

        self.assertEqual(info.navigation_source, "epub2_ncx")
        self.assertEqual(info.navigation[0].target, "OPS/text/chapter.xhtml#chapter-1")

    def test_navigation_mapping_and_quality_record_partial_source_evidence(self) -> None:
        pages = self.extract.domain.epub_sections(
            "## Chapter 1: First\nText\n## Chapter 2: Second\nText\n## Chapter 3: Third\nText",
            tuple(
                SimpleNamespace(level = 1, title = title, target_heading = title)
                for title in ("Chapter 1: First", "Chapter 2: Second", "Chapter 3: Third")
            ),
        )
        nav = tuple(
            self.outline.entities.EpubNavigationEntry(level = 1, title = page.headings[0].text, target = f"x{index}.xhtml")
            for index, page in enumerate(pages, start = 1)
        )

        entries, mapped_count = self.outline.domain.map_epub_navigation(pages, nav)
        quality = self.outline.domain.assess_outline(
            entries,
            len(pages),
            source = "epub3_nav",
            source_entry_count = 4,
            mapped_entry_count = mapped_count,
        )

        self.assertEqual(mapped_count, 3)
        self.assertEqual(quality["status"], "partial")
        self.assertEqual(quality["mapping_coverage"], 0.75)
        self.assertIn("source_entries_unmapped", quality["issues"])

    def test_long_single_chapter_outline_is_flagged_as_collapsed(self) -> None:
        entries = [self.outline.entities.OutlineEntry(level = 1, title = "The whole book", page = 1)]

        quality = self.outline.domain.assess_outline(
            entries,
            80,
            source = "pdf_bookmarks",
            source_entry_count = 1,
            mapped_entry_count = 1,
        )

        self.assertEqual(quality["status"], "collapsed")
        self.assertIn("outline_collapsed_to_one_or_fewer_chapters", quality["issues"])

    def test_outline_uses_chapter_level_beneath_named_parts(self) -> None:
        entries = [
            self.outline.entities.OutlineEntry(level = 1, title = "Part I", page = 1),
            self.outline.entities.OutlineEntry(level = 2, title = "The First Principle", page = 2),
            self.outline.entities.OutlineEntry(level = 2, title = "The Second Principle", page = 8),
            self.outline.entities.OutlineEntry(level = 2, title = "The Third Principle", page = 14),
            self.outline.entities.OutlineEntry(level = 1, title = "Part II", page = 20),
            self.outline.entities.OutlineEntry(level = 2, title = "The Fourth Principle", page = 21),
            self.outline.entities.OutlineEntry(level = 2, title = "The Fifth Principle", page = 27),
            self.outline.entities.OutlineEntry(level = 2, title = "The Sixth Principle", page = 33),
        ]

        chapters = self.outline.domain.chapter_ranges(entries, 40)

        self.assertEqual([chapter["title"] for chapter in chapters], [
            "The First Principle",
            "The Second Principle",
            "The Third Principle",
            "The Fourth Principle",
            "The Fifth Principle",
            "The Sixth Principle",
        ])

    def test_outline_validator_rejects_source_entries_that_move_backwards(self) -> None:
        entries = [
            self.outline.entities.OutlineEntry(level = 1, title = "Later chapter", page = 18),
            self.outline.entities.OutlineEntry(level = 1, title = "Earlier chapter", page = 6),
        ]

        quality = self.outline.domain.assess_outline(
            entries,
            40,
            source = "pdf_bookmarks",
        )

        self.assertEqual(quality["status"], "unusable")
        self.assertIn("source_outline_page_order_regresses", quality["issues"])

    def test_pdf_bookmarks_align_to_nearby_source_page_headings(self) -> None:
        entries = [
            self.outline.entities.OutlineEntry(level = 1, title = "Chapter 1: The First Principle", page = 3),
            self.outline.entities.OutlineEntry(level = 1, title = "Chapter 2: The Second Principle", page = 9),
        ]

        aligned, matches = self.outline.domain.align_outline_to_headings(
            entries,
            {
                4: ["The First Principle"],
                10: ["The Second Principle"],
            },
            20,
        )

        self.assertEqual(matches, 2)
        self.assertEqual([item.page for item in aligned], [4, 10])

    def test_page_manifest_marks_empty_heading_evidence_as_captured(self) -> None:
        entry = domains.bd.ingestion.source.storage.domain.page_entry(
            page_no = 1,
            key = "book/pages/1.md",
            chars = 10,
            headings = 0,
            tables = 0,
            pictures = 0,
            formulas = 0,
            figures = [],
            section_path = [],
            heading_evidence = [],
        )

        self.assertEqual(entry["heading_evidence"], [])
        self.assertTrue(entry["heading_evidence_captured"])

    def test_markdown_heading_evidence_preserves_levels_and_ignores_code_examples(self) -> None:
        evidence = self.extract.domain.markdown_heading_evidence(
            "# Chapter 1\n\n```markdown\n## fake heading\n```\n\n### Section 1.1\n",
        )

        self.assertEqual(evidence, [
            {"level": 1, "title": "Chapter 1"},
            {"level": 3, "title": "Section 1.1"},
        ])

    def _write_epub3(self, path: Path) -> None:
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("mimetype", "application/epub+zip")
            archive.writestr(
                "META-INF/container.xml",
                '<container><rootfiles><rootfile full-path="OPS/book.opf"/></rootfiles></container>',
            )
            archive.writestr(
                "OPS/book.opf",
                '<package><metadata><title>Example</title></metadata>'
                '<manifest><item id="nav" href="nav.xhtml" properties="nav"/>'
                '<item id="chapter" href="text/chapter.xhtml"/></manifest>'
                '<spine><itemref idref="chapter"/></spine></package>',
            )
            archive.writestr(
                "OPS/nav.xhtml",
                '<html xmlns:epub="http://www.idpf.org/2007/ops"><body><nav epub:type="toc">'
                '<ol><li><a href="text/chapter.xhtml#strategy-1">Strategy 1: Know the Terrain</a></li></ol>'
                '</nav></body></html>',
            )
            archive.writestr(
                "OPS/text/chapter.xhtml",
                '<html><body><h1 id="strategy-1">Strategy 1: Know the Terrain</h1></body></html>',
            )

    def _write_epub2(self, path: Path) -> None:
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("mimetype", "application/epub+zip")
            archive.writestr(
                "META-INF/container.xml",
                '<container><rootfiles><rootfile full-path="OPS/book.opf"/></rootfiles></container>',
            )
            archive.writestr(
                "OPS/book.opf",
                '<package><metadata><title>Example</title></metadata>'
                '<manifest><item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>'
                '<item id="chapter" href="text/chapter.xhtml"/></manifest>'
                '<spine toc="ncx"><itemref idref="chapter"/></spine></package>',
            )
            archive.writestr(
                "OPS/toc.ncx",
                '<ncx><navMap><navPoint><navLabel><text>Chapter 1: First</text></navLabel>'
                '<content src="text/chapter.xhtml#chapter-1"/></navPoint></navMap></ncx>',
            )
            archive.writestr(
                "OPS/text/chapter.xhtml",
                '<html><body><h1 id="chapter-1">Chapter 1: First</h1></body></html>',
            )


if __name__ == "__main__":
    unittest.main()
