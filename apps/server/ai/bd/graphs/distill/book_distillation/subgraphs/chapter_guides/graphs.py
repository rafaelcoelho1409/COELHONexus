"""Compile chapter retrieval, bounded synthesis, merge, and selective review."""
from __future__ import annotations
import domains
from ... import entities, service, states
from ...... import nodes

from langgraph.graph import END, START, StateGraph


def chapter_guides_graph():
    """Compile the complete chapter guide production workflow."""
    workflow = StateGraph(
        states.DistillRunState,
        context_schema = entities.DistillDependencies,
    )
    workflow.add_node(
        "prepare_chapters",
        nodes.distill.book_distillation.subgraphs.chapter_guides.prepare_chapters.node.prepare_chapters,
    )
    workflow.add_node(
        "retrieve_chapter_context",
        nodes.distill.book_distillation.subgraphs.chapter_guides.retrieve_chapter_context.node.retrieve_chapter_context,
    )
    workflow.add_node(
        "dispatch_chapter_synthesis",
        nodes.distill.book_distillation.subgraphs.chapter_guides.dispatch_chapter_synthesis.node.dispatch_chapter_synthesis,
    )
    workflow.add_node(
        "synthesize_chapter",
        nodes.distill.book_distillation.subgraphs.chapter_guides.synthesize_chapter.node.synthesize_chapter,
        retry_policy = service.provider_retry_policy(
            retry_capacity_errors = False,
            max_attempts = domains.bd.distill.ai.params.CHAPTER_SYNTHESIS_NODE_RETRY_ATTEMPTS,
        ),
    )
    workflow.add_node(
        "merge_chapter_parts",
        nodes.distill.book_distillation.subgraphs.chapter_guides.merge_chapter_parts.node.merge_chapter_parts,
    )
    workflow.add_node(
        "review_chapter_coverage",
        nodes.distill.book_distillation.subgraphs.chapter_guides.review_chapter_coverage.node.review_chapter_coverage,
    )

    workflow.add_edge(START, "prepare_chapters")
    workflow.add_conditional_edges(
        "prepare_chapters",
        nodes.distill.book_distillation.subgraphs.chapter_guides.prepare_chapters.node.dispatch_chapter_retrievals,
        ["retrieve_chapter_context"],
    )
    workflow.add_edge("retrieve_chapter_context", "dispatch_chapter_synthesis")
    workflow.add_conditional_edges(
        "dispatch_chapter_synthesis",
        nodes.distill.book_distillation.subgraphs.chapter_guides.dispatch_chapter_synthesis.node.route_chapter_synthesis,
        ["synthesize_chapter"],
    )
    workflow.add_edge("synthesize_chapter", "merge_chapter_parts")
    workflow.add_edge("merge_chapter_parts", "review_chapter_coverage")
    workflow.add_edge("review_chapter_coverage", END)
    return workflow.compile()
