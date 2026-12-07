"""ycs/ask/retriever — structured-output Pydantic for the entity-extraction LLM call.
"""
from __future__ import annotations

from pydantic import BaseModel, Field


class ExtractedEntities(BaseModel):
    """Concrete entity names identified in a query for graph retrieval."""
    entities: list[str] = Field(
        description = (
            "Up to 12 concise, concrete entity names from the query. Include people, "
            "organizations, named places, works, channels, or specific named concepts. "
            "Exclude generic words such as video, theme, topic, content, and transcript. "
            "Use an empty list for broad questions with no concrete entities."
        ),
    )
