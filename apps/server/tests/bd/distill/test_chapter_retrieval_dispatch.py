from __future__ import annotations

import unittest

import ai


class ChapterSynthesisDispatchTests(unittest.TestCase):
    def test_dispatches_prepared_guide_parts_without_index_retrieval(self) -> None:
        first_part = {"chapter_id": "part-a", "part_index": 0}
        second_part = {"chapter_id": "part-b", "part_index": 1}
        another_source_chapter = {"chapter_id": "part-c", "part_index": 0}
        state = {
            "book_id": "book-a",
            "run_id": "run-a",
            "chapter_group_refs": [
                {
                    "structure_id": "chapter-a",
                    "chapter_refs": [first_part, second_part],
                },
                {
                    "structure_id": "chapter-b",
                    "chapter_refs": [another_source_chapter],
                },
            ],
        }

        sends = ai.bd.nodes.distill.book_distillation.subgraphs.chapter_guides.dispatch_chapter_synthesis.node.route_chapter_synthesis(
            state,
        )

        self.assertEqual(len(sends), 3)
        self.assertEqual(
            [send.arg["chapter_batch"][0]["chapter_id"] for send in sends],
            ["part-a", "part-b", "part-c"],
        )
        self.assertTrue(
            all("chapter_retrieval_context" not in send.arg for send in sends)
        )


if __name__ == "__main__":
    unittest.main()
