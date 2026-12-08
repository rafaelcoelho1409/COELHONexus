"""Run Ask's Neo4j retrieval specialist."""

from __future__ import annotations
from .. import service


async def retrieve(state: dict, context) -> dict:
    results = await service.execute_source(
        "neo4j",
        state,
        context,
    )
    return {"neo4j_results": results}
