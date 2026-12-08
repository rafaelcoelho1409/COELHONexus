"""Route chapter guide output into external research and report stages."""

from __future__ import annotations
import domains
from ...... import graphs

from langchain_core.runnables import RunnableConfig
from langgraph.types import Send


def prepare_parallel_stages(
    _state: graphs.distill.book_distillation.states.DistillRunState,
) -> dict:
    """Create a checkpoint boundary before routing into retrieval or report replay."""
    return {}


def dispatch_parallel_stages(
    state: graphs.distill.book_distillation.states.DistillRunState,
    config: RunnableConfig,
) -> list[Send]:
    """Route the run into retrieval or the requested report replay stage."""
    refs = state.get("reviewed_chapters", [])
    if not refs:
        raise ValueError("chapter coverage review produced no guide artifacts")
    identity = domains.bd.distill.ai.domain.graph_identity(state)
    configurable = config.get("configurable") or {}
    replay_target_node = configurable.get("distill_replay_target")
    if replay_target_node not in domains.bd.distill.ai.params.GRAPH_NODES:
        replay_target_node = None
    if replay_target_node in {
        "build_chapter_visuals",
        "synthesize_book",
        "research_context",
        "write_decision_brief",
    }:
        report_entry_node = "book_report"
    else:
        report_entry_node = "book_retrieval"
    report_payload = {
        **identity,
        "report_chapters": refs,
        "synthesized_chapters": [
            chapter_ref
            for logical_chapter in refs
            for chapter_ref in logical_chapter["chapter_refs"]
        ],
        "replay_target_node": replay_target_node,
    }
    chapter_page_ranges = [
        (chapter["first_page"], chapter["last_page"]) for chapter in refs
    ]
    report_payload["source_pages"] = [
        page
        for page in state.get("source_pages", [])
        if isinstance(page, dict)
        and type(page.get("page_number")) is int
        and any(
            first_page <= page["page_number"] <= last_page
            for first_page, last_page in chapter_page_ranges
        )
    ]
    title = state.get("title")
    if isinstance(title, str) and title:
        report_payload["title"] = title
    for key in ("book_synthesis_key", "research_context_key", "decision_brief_key"):
        value = state.get(key)
        if isinstance(value, str) and value:
            report_payload[key] = value
    return [Send(report_entry_node, report_payload)]


def dispatch_chapter_visuals(
    state: graphs.distill.book_distillation.states.DistillRunState,
    config: RunnableConfig,
) -> list[Send]:
    """Fan out chapter visuals after verified chapter research has been persisted."""
    refs = state.get("reviewed_chapters") or state.get("report_chapters", [])
    if not refs:
        raise ValueError("chapter coverage review produced no guide artifacts")
    size = domains.bd.distill.ai.params.FANOUT_VISUAL_CHAPTER_BATCH_SIZE
    identity = domains.bd.distill.ai.domain.graph_identity(state)
    configurable = config.get("configurable") or {}
    replay_target_node = configurable.get("distill_replay_target")
    if replay_target_node not in domains.bd.distill.ai.params.GRAPH_NODES:
        replay_target_node = None

    visual_tasks = []
    for index in range(0, len(refs), size):
        chapter_batch = refs[index : index + size]
        page_ranges = [
            (chapter["first_page"], chapter["last_page"]) for chapter in chapter_batch
        ]
        source_pages = [
            page
            for page in state.get("source_pages", [])
            if isinstance(page, dict)
            and type(page.get("page_number")) is int
            and any(
                first_page <= page["page_number"] <= last_page
                for first_page, last_page in page_ranges
            )
        ]
        visual_tasks.append(
            Send(
                "build_chapter_visuals",
                {
                    **identity,
                    "logical_chapter_batch": chapter_batch,
                    "source_pages": source_pages,
                    "total_logical_chapters": len(refs),
                    "replay_target_node": replay_target_node,
                    "research_context_key": state.get("research_context_key")
                    or domains.bd.distill.ai.keys.research_context_key(
                        state["book_id"],
                        state["run_id"],
                    ),
                },
            )
        )
    return visual_tasks
