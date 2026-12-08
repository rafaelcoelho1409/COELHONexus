from __future__ import annotations

import unittest

import domains


class ChapterStructureInferenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.domain = domains.bd.distill.ai.domain

    def test_numbered_chapters_require_sequential_source_headings(self) -> None:
        inferred = self.domain.infer_numbered_chapter_structure(
            {
                1: ["The 33 Strategies of War"],
                4: ["Strategy 1 — Declare war on your enemies"],
                12: ["Strategy 2 — Do not fight the last war"],
                19: ["Strategy 3 — Amid the turmoil of events"],
            },
            {1: "preface", 4: "core", 12: "core", 19: "core"},
            "The 33 Strategies of War",
        )

        self.assertEqual([chapter["first_page"] for chapter in inferred], [4, 12, 19])
        self.assertEqual(len(inferred), 3)
        self.assertTrue(
            all(
                chapter["structure_inference"] == "sequential_numbered_page_headings"
                for chapter in inferred
            )
        )

    def test_unnumbered_fallback_uses_only_repeated_top_level_heading_evidence(
        self,
    ) -> None:
        inferred = self.domain.infer_heading_chapter_structure(
            {
                2: ["Introduction", "The opening subsection"],
                7: ["Principles of Strategy", "A supporting detail"],
                13: ["Applying the Method", "A final detail"],
            },
            {2: "core", 7: "core", 13: "core"},
            "A Practical Book",
            {2: [2, 3], 7: [2, 3], 13: [2, 3]},
        )

        self.assertEqual(
            [item["title"] for item in inferred],
            [
                "Introduction",
                "Principles of Strategy",
                "Applying the Method",
            ],
        )
        self.assertEqual(inferred[0]["last_page"], 6)

    def test_repeated_heading_fallback_requires_three_distinct_pages(self) -> None:
        inferred = self.domain.infer_heading_chapter_structure(
            {2: ["Introduction"], 3: ["Principles"], 4: ["Application"]},
            {2: "core", 3: "core", 4: "reference"},
            "Example",
        )

        self.assertEqual(inferred, [])

    def test_arbitration_retains_usable_outline_and_preserves_both_candidates(
        self,
    ) -> None:
        source = [{"title": "Part One", "first_page": 1, "last_page": 40}]
        inferred = [
            {
                "title": f"Chapter {index}",
                "first_page": index * 10,
                "last_page": index * 10 + 9,
            }
            for index in range(1, 4)
        ]

        resolution = self.domain.arbitrate_chapter_structure(
            source,
            inferred,
            {"status": "usable", "selected_source": "pdf_bookmarks"},
        )

        self.assertEqual(resolution["selected_structure"], "ingestion")
        self.assertEqual(resolution["chapters"], source)
        self.assertEqual(resolution["inferred_chapters_candidate"], inferred)

    def test_arbitration_uses_richer_page_backed_candidate_for_collapsed_outline(
        self,
    ) -> None:
        source = [{"title": "The whole book", "first_page": 1, "last_page": 40}]
        inferred = [
            {
                "title": f"Chapter {index}",
                "first_page": index * 10,
                "last_page": index * 10 + 9,
            }
            for index in range(1, 4)
        ]

        resolution = self.domain.arbitrate_chapter_structure(
            source,
            inferred,
            {"status": "collapsed", "selected_source": "pdf_bookmarks"},
        )

        self.assertEqual(resolution["selected_structure"], "page_heading_inference")
        self.assertEqual(resolution["chapters"], inferred)
        self.assertEqual(resolution["source_chapters_candidate"], source)


if __name__ == "__main__":
    unittest.main()
