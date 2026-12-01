"""Compile book synthesis, external context, and decision brief stages."""
from __future__ import annotations
from ... import entities, service, states
from ...... import nodes

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send


def _route_start(state: states.DistillRunState) -> str:
    """Enter at the requested report stage when replaying a leaf node."""
    replay_target = state.get("replay_target_node")
    if replay_target in {"synthesize_book", "research_context"}:
        return replay_target
    if replay_target in {"build_chapter_visuals", "write_decision_brief"}:
        return "research_context"
    return "synthesize_book"


def _dispatch_report_stages(
    state: states.DistillRunState,
    config: RunnableConfig,
) -> list[Send]:
    """Build chapter visuals from verified research while writing the brief in parallel."""
    visual_sends = nodes.distill.book_distillation.main.dispatch_parallel_stages.node.dispatch_chapter_visuals(
        state,
        config,
    )
    writer_keys = (
        "book_id",
        "run_id",
        "title",
        "book_synthesis_key",
        "research_context_key",
        "decision_brief_key",
        "synthesized_chapters",
        "completed_chapters",
        "replay_target_node",
    )
    writer_state = {key: state[key] for key in writer_keys if key in state}
    return [*visual_sends, Send("write_decision_brief", writer_state)]


def book_report_graph():
    """Compile the report stages as one resumable subgraph."""
    workflow = StateGraph(
        states.DistillRunState,
        context_schema = entities.DistillDependencies,
    )
    workflow.add_node(
        "synthesize_book",
        nodes.distill.book_distillation.subgraphs.book_report.synthesize_book.node.synthesize_book,
        retry_policy = service.provider_retry_policy(),
    )
    workflow.add_node(
        "research_context",
        nodes.distill.book_distillation.subgraphs.book_report.research_context.node.research_context,
        retry_policy = service.provider_retry_policy(),
    )
    workflow.add_node(
        "build_chapter_visuals",
        nodes.distill.book_distillation.main.build_chapter_visuals.node.build_chapter_visuals,
        retry_policy = service.provider_retry_policy(),
    )
    workflow.add_node(
        "write_decision_brief",
        nodes.distill.book_distillation.subgraphs.book_report.write_decision_brief.node.write_decision_brief,
        retry_policy = service.provider_retry_policy(),
    )

    workflow.add_conditional_edges(
        START,
        _route_start,
        ["synthesize_book", "research_context"],
    )
    workflow.add_edge("synthesize_book", "research_context")
    workflow.add_conditional_edges(
        "research_context",
        _dispatch_report_stages,
        ["build_chapter_visuals", "write_decision_brief"],
    )
    workflow.add_edge(["build_chapter_visuals", "write_decision_brief"], END)
    return workflow.compile()
