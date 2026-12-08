"""Run Ask's Qdrant retrieval specialist."""

from __future__ import annotations
from .. import service


async def retrieve(state: dict, context) -> dict:
    results = await service.execute_source(
        "qdrant",
        state,
        context,
    )
    return {"qdrant_results": results}
