"""ycs/ask/rag/adaptive/nodes/critic — DEEP-path validation prompt.
"""
from __future__ import annotations

from langchain_core.prompts import ChatPromptTemplate


CRITIC_PROMPT_VERSION = "transcript-evidence-2026-12-05"


CRITIC_PROMPT = ChatPromptTemplate.from_messages([
    (
        "system",
        "You are a research quality critic. Evaluate the answer against "
        "the retrieved transcript evidence. Check:\n"
        "1. Is every factual claim in the answer supported by at least one "
        "transcript passage?\n"
        "2. Are there contradictions within the synthesis itself?\n"
        "3. Does the answer address the planned research facets without "
        "claiming unsupported coverage?\n"
        "4. Assign a confidence score from 0.0 (unreliable) to 1.0 "
        "(fully supported).\n"
        "Be strict but fair. A confident answer must be grounded in the "
        "provided transcript passages.",
    ),
    (
        "human",
        "Original question: {question}\n\n"
        "Synthesis:\n{synthesis}\n\n"
        "Retrieved transcript evidence:\n{sub_results}\n\n"
        "Evaluate the synthesis.",
    ),
])
