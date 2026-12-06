"""YCS conversation-only answer service."""
from __future__ import annotations

import domains


async def direct_answer(state: dict, llm) -> dict:
    return await domains.ycs.ask.rag.adaptive.nodes.direct_answer.node.direct_answer(
        state, llm
    )
