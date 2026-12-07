"""Stable YCS prompt names and their local fallback constants."""

ASK_PROMPTS = {
    "ycs.ask.rag.classify": (
        "ai.ycs.nodes.ask.adaptive.main.prepare.classify.prompts",
        "CLASSIFY_PROMPT",
    ),
    "ycs.ask.rag.contextualize": (
        "ai.ycs.nodes.ask.adaptive.main.prepare.contextualize.prompts",
        "CONTEXTUALIZE_PROMPT",
    ),
    "ycs.ask.rag.direct_answer": (
        "ai.ycs.nodes.ask.adaptive.main.direct_answer.prompts",
        "DIRECT_ANSWER_PROMPT",
    ),
    "ycs.ask.rag.plan": (
        "ai.ycs.nodes.ask.adaptive.main.plan_research.prompts",
        "PLAN_FALLBACK_PROMPT",
    ),
    "ycs.ask.rag.fallback_answer": (
        "ai.ycs.agents.ask.answer.fallback_answer.prompts",
        "FALLBACK_PROMPT",
    ),
    "ycs.ask.rag.external_search": (
        "ai.ycs.agents.ask.answer.fallback_answer.prompts",
        "EXTERNAL_SEARCH_PROMPT",
    ),
}
