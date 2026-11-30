"""Join chapter retrieval results and fan them out to bounded synthesis tasks."""
from __future__ import annotations
import domains
from ....... import graphs

from langgraph.runtime import Runtime
from langgraph.types import Send


def _synthesis_sends(
    state: graphs.distill.book_distillation.states.DistillRunState,
) -> list[Send]:
    retrieval_refs = {
        ref["retrieval_id"]: ref
        for ref in state.get("chapter_retrieval_refs", [])
    }
    retrieval_results = state.get("chapter_retrieval_results", [])
    result_ids = {result.get("retrieval_id") for result in retrieval_results}
    missing_retrievals = set(retrieval_refs) - result_ids
    unexpected_retrievals = result_ids - set(retrieval_refs)
    if missing_retrievals or unexpected_retrievals:
        raise ValueError(
            "chapter retrieval did not complete its plan "
            f"(missing={len(missing_retrievals)}, unexpected={len(unexpected_retrievals)})",
        )

    identity = domains.bd.distill.ai.domain.graph_identity(state)
    sends = []
    for retrieval_result in retrieval_results:
        retrieval_id = retrieval_result.get("retrieval_id")
        retrieval_ref = retrieval_refs.get(retrieval_id)
        if retrieval_ref is None:
            raise ValueError(
                f"chapter retrieval result {retrieval_id!r} has no matching retrieval reference",
            )
        chapter_refs = retrieval_ref.get("chapter_refs", [])
        if not chapter_refs:
            raise ValueError(f"chapter retrieval {retrieval_id!r} did not produce guide inputs")
        retrieved_chapter_ids = set(retrieval_result.get("chapter_ids", []))
        expected_chapter_ids = {ref["chapter_id"] for ref in chapter_refs}
        if retrieved_chapter_ids != expected_chapter_ids:
            raise ValueError(
                f"chapter retrieval {retrieval_id!r} returned an incomplete guide-input set",
            )
        for ref in chapter_refs:
            sends.append(Send("synthesize_chapter", {
                **identity,
                "chapter_batch": [ref],
                "chapter_retrieval_context": retrieval_result,
            }))
    if not sends:
        raise ValueError("chapter retrieval did not produce any guide inputs")
    return sends


async def dispatch_chapter_synthesis(
    graph_state: graphs.distill.book_distillation.states.DistillRunState,
    runtime: Runtime[graphs.distill.book_distillation.entities.DistillDependencies],
) -> dict:
    """Validate the merged retrieval fan-out at a checkpointed graph barrier."""
    dependencies = runtime.context

    async def execute() -> dict:
        _synthesis_sends(graph_state)
        return {}

    return await graphs.service.run_node(
        dependencies.progress_callback,
        "dispatch_chapter_synthesis",
        execute,
        controls = dependencies.controls,
    )


def route_chapter_synthesis(
    state: graphs.distill.book_distillation.states.DistillRunState,
) -> list[Send]:
    """Fan out one synthesis task per prepared guide part after the retrieval join."""
    return _synthesis_sends(state)
