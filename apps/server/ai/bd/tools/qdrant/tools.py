"""DeepAgents tool for BD Qdrant retrieval."""

from __future__ import annotations
from .. import retrieval

from langchain.tools import ToolRuntime, tool


@tool
async def retrieve_qdrant(
    query: str, runtime: ToolRuntime[retrieval.entities.RetrievalSession]
) -> str:
    """Search the current BD book index using dense and sparse semantic retrieval."""
    return await retrieval.service.call_source_tool(
        runtime.context,
        query,
        source="qdrant",
    )
