from __future__ import annotations

import unittest

import domains


class OutlineStructureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.outline = domains.bd.ingestion.source.outline
        self.extract = domains.bd.ingestion.source.extract

    def test_long_single_chapter_outline_is_flagged_as_collapsed(self) -> None:
        entries = [
            self.outline.entities.OutlineEntry(level=1, title="The whole book", page=1)
        ]

        quality = self.outline.domain.assess_outline(
            entries,
            80,
            source="pdf_bookmarks",
            source_entry_count=1,
            mapped_entry_count=1,
        )

        self.assertEqual(quality["status"], "collapsed")
        self.assertIn("outline_collapsed_to_one_or_fewer_chapters", quality["issues"])

    def test_outline_uses_chapter_level_beneath_named_parts(self) -> None:
        entries = [
            self.outline.entities.OutlineEntry(level=1, title="Part I", page=1),
            self.outline.entities.OutlineEntry(
                level=2, title="The First Principle", page=2
            ),
            self.outline.entities.OutlineEntry(
                level=2, title="The Second Principle", page=8
            ),
            self.outline.entities.OutlineEntry(
                level=2, title="The Third Principle", page=14
            ),
            self.outline.entities.OutlineEntry(level=1, title="Part II", page=20),
            self.outline.entities.OutlineEntry(
                level=2, title="The Fourth Principle", page=21
            ),
            self.outline.entities.OutlineEntry(
                level=2, title="The Fifth Principle", page=27
            ),
            self.outline.entities.OutlineEntry(
                level=2, title="The Sixth Principle", page=33
            ),
        ]

        chapters = self.outline.domain.chapter_ranges(entries, 40)

        self.assertEqual(
            [chapter["title"] for chapter in chapters],
            [
                "The First Principle",
                "The Second Principle",
                "The Third Principle",
                "The Fourth Principle",
                "The Fifth Principle",
                "The Sixth Principle",
            ],
        )

    def test_outline_validator_rejects_source_entries_that_move_backwards(self) -> None:
        entries = [
            self.outline.entities.OutlineEntry(level=1, title="Later chapter", page=18),
            self.outline.entities.OutlineEntry(
                level=1, title="Earlier chapter", page=6
            ),
        ]

        quality = self.outline.domain.assess_outline(
            entries,
            40,
            source="pdf_bookmarks",
        )

        self.assertEqual(quality["status"], "unusable")
        self.assertIn("source_outline_page_order_regresses", quality["issues"])

    def test_pdf_bookmarks_align_to_nearby_source_page_headings(self) -> None:
        entries = [
            self.outline.entities.OutlineEntry(
                level=1, title="Chapter 1: The First Principle", page=3
            ),
            self.outline.entities.OutlineEntry(
                level=1, title="Chapter 2: The Second Principle", page=9
            ),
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
            page_no=1,
            key="book/pages/1.md",
            chars=10,
            headings=0,
            tables=0,
            pictures=0,
            formulas=0,
            figures=[],
            section_path=[],
            heading_evidence=[],
        )

        self.assertEqual(entry["heading_evidence"], [])
        self.assertTrue(entry["heading_evidence_captured"])

    def test_markdown_heading_evidence_preserves_levels_and_ignores_code_examples(
        self,
    ) -> None:
        evidence = self.extract.domain.markdown_heading_evidence(
            "# Chapter 1\n\n```markdown\n## fake heading\n```\n\n### Section 1.1\n",
        )

        self.assertEqual(
            evidence,
            [
                {"level": 1, "title": "Chapter 1"},
                {"level": 3, "title": "Section 1.1"},
            ],
        )


if __name__ == "__main__":
    unittest.main()
