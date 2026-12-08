"""ycs/ask/retriever — entity-extraction prompt for the Neo4j retriever.
Lives under `retriever/` because it's owned by the Neo4j retriever and
nothing else uses it — keeping it co-located avoids a cross-module
import that would otherwise have to live in a `prompts/` package."""

from __future__ import annotations

from langchain_core.prompts import ChatPromptTemplate


RETRIEVER_PROMPT_VERSION = "neo4j-entity-extraction:v3:2026-12-06"


ENTITY_EXTRACTION_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            (
                "Return one object with an `entities` array containing at most 12 concrete names "
                "that can anchor a knowledge-graph lookup: "
                "people, organizations, named places, named works, channels, and specific named "
                "concepts. For broad questions with no such entity, return an empty `entities` array; "
                "never return a bare list. "
                "Do not return generic task words such as video, content, theme, topic, pattern, "
                "transcript, or question; do not enumerate the candidate list; do not include "
                "reasoning, explanations, control tokens, or words copied from hidden model output. "
                "Return concise names only. Preserve the language and spelling used by the user.\n\n"
                "Indexed graph-name candidates are a hint, not source text. Use only a candidate "
                "that is clearly relevant to the user's question; never emit the whole list:\n"
                "{known_entities}"
            ),
        ),
        ("human", "{query}"),
    ]
)
