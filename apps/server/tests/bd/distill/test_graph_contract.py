from __future__ import annotations

import unittest

import ai, domains


class DistillGraphContractTests(unittest.TestCase):
    def test_graph_compiles_with_typed_context_and_declared_node_order(self) -> None:
        graph = ai.bd.graphs.distill.book_distillation.service.distill_graph()

        self.assertEqual(
            tuple(
                node
                for node in domains.bd.distill.ai.params.LANGGRAPH_NODES
                if node in graph.get_graph().nodes
            ),
            domains.bd.distill.ai.params.LANGGRAPH_NODES,
        )
        self.assertIn("unit_extraction", graph.get_graph().nodes)
        self.assertIn("chapter_guides", graph.get_graph().nodes)
        self.assertIn("book_retrieval", graph.get_graph().nodes)
        self.assertIn("book_report", graph.get_graph().nodes)
        self.assertIn("dispatch_parallel_stages", graph.get_graph().nodes)
        self.assertNotIn("report_pipeline", graph.get_graph().nodes)
        for node in (
            "synthesize_book",
            "research_context",
            "write_decision_brief",
        ):
            self.assertNotIn(node, graph.get_graph().nodes)
        self.assertIn("publish_report", graph.get_graph().nodes)

    def test_graph_manifest_matches_each_compiled_langgraph_level(self) -> None:
        compiled_graphs = {
            "book_distillation": ai.bd.graphs.distill.book_distillation.service.distill_graph(),
            "unit_extraction": ai.bd.graphs.distill.book_distillation.subgraphs.unit_extraction.graphs.unit_extraction_graph(),
            "chapter_guides": ai.bd.graphs.distill.book_distillation.subgraphs.chapter_guides.graphs.chapter_guides_graph(),
            "book_retrieval": ai.bd.graphs.distill.book_distillation.subgraphs.book_retrieval.graphs.book_retrieval_graph(),
            "book_report": ai.bd.graphs.distill.book_distillation.subgraphs.book_report.graphs.book_report_graph(),
        }
        manifest = domains.bd.distill.ai.service.graph_manifest()
        graph_levels = {level["id"]: level for level in manifest["graphs"]}

        self.assertEqual(manifest["root_graph_id"], "book_distillation")
        self.assertEqual(set(compiled_graphs), set(graph_levels))
        for graph_id, compiled in compiled_graphs.items():
            actual = compiled.get_graph()
            declared = graph_levels[graph_id]
            actual_nodes = set(actual.nodes)
            declared_nodes = {node["id"] for node in declared["nodes"]}
            self.assertEqual(declared_nodes, actual_nodes, graph_id)

            actual_edges = {
                (edge.source, edge.target, edge.conditional) for edge in actual.edges
            }
            declared_edges = {
                (edge["source"], edge["target"], edge["conditional"])
                for edge in declared["edges"]
            }
            self.assertEqual(declared_edges, actual_edges, graph_id)

            declared_replayable = {
                node["id"] for node in declared["nodes"] if node["replayable"]
            }
            expected_replayable = (
                set(domains.bd.distill.ai.params.GRAPH_NODES) & declared_nodes
            )
            self.assertEqual(declared_replayable, expected_replayable, graph_id)

        root = graph_levels["book_distillation"]
        root_nodes = {node["id"]: node for node in root["nodes"]}
        self.assertEqual(root_nodes["chapter_guides"]["kind"], "subgraph")
        self.assertEqual(root_nodes["dispatch_parallel_stages"]["kind"], "control")
        self.assertFalse(root_nodes["dispatch_parallel_stages"]["replayable"])


if __name__ == "__main__":
    unittest.main()
