"""Run Ask's Elasticsearch retrieval specialist."""

from __future__ import annotations
from .. import service


async def retrieve(state: dict, context) -> dict:
    results = await service.execute_source(
        "elasticsearch",
        state,
        context,
    )
    return {"elasticsearch_results": results}
