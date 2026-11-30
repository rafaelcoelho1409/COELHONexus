from __future__ import annotations

import unittest

import ai


class ChapterRetrievalDispatchTests(unittest.TestCase):
    def test_dispatches_only_guide_parts_for_the_completed_retrieval(self) -> None:
        first_part = {"chapter_id": "part-a", "part_index": 0}
        second_part = {"chapter_id": "part-b", "part_index": 1}
        another_source_chapter = {"chapter_id": "part-c", "part_index": 0}
        current_retrieval = {
            "retrieval_id": "retrieval-a",
            "chapter_refs": [first_part, second_part],
        }
        state = {
            "book_id": "book-a",
            "run_id": "run-a",
            "chapter_refs": [first_part, second_part, another_source_chapter],
            "chapter_retrieval_refs": [
                current_retrieval,
                {
                    "retrieval_id": "retrieval-b",
                    "chapter_refs": [another_source_chapter],
                },
            ],
            "chapter_retrieval_results": [
                {
                    "retrieval_id": "retrieval-a",
                    "chapter_ids": ["part-a", "part-b"],
                    "query": "chapter query",
                    "evidence": [],
                    "source_status": {},
                    "source_queries": {},
                },
            ],
        }

        sends = ai.bd.nodes.distill.book_distillation.subgraphs.chapter_guides.prepare_chapters.node.dispatch_chapter_synthesis(
            state,
        )

        self.assertEqual(len(sends), 2)
        self.assertEqual(
            [send.arg["chapter_batch"][0]["chapter_id"] for send in sends],
            ["part-a", "part-b"],
        )
        self.assertTrue(
            all(send.arg["chapter_retrieval_context"]["retrieval_id"] == "retrieval-a" for send in sends),
        )


if __name__ == "__main__":
    unittest.main()
