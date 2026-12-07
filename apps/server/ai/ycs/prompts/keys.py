"""Stable YCS prompt names and their local fallback constants."""

RAG_PROMPTS = {
    "ycs.ask.rag.classify": (
        "domains.ycs.ask.rag.adaptive.nodes.classify.prompts",
        "CLASSIFY_PROMPT",
    ),
    "ycs.ask.rag.contextualize": (
        "domains.ycs.ask.rag.adaptive.nodes.contextualize.prompts",
        "CONTEXTUALIZE_PROMPT",
    ),
    "ycs.ask.rag.critic": (
        "domains.ycs.ask.rag.adaptive.nodes.critic.prompts",
        "CRITIC_PROMPT",
    ),
    "ycs.ask.rag.direct_answer": (
        "domains.ycs.ask.rag.adaptive.nodes.direct_answer.prompts",
        "DIRECT_ANSWER_PROMPT",
    ),
    "ycs.ask.rag.plan": (
        "domains.ycs.ask.rag.adaptive.nodes.plan.prompts",
        "PLAN_FALLBACK_PROMPT",
    ),
    "ycs.ask.rag.subagent": (
        "domains.ycs.ask.rag.adaptive.nodes.subagent.prompts",
        "REPHRASE_PROMPT",
    ),
    "ycs.ask.rag.synthesize": (
        "domains.ycs.ask.rag.adaptive.nodes.synthesize.prompts",
        "SYNTHESIZE_PROMPT",
    ),
    "ycs.ask.rag.corroborate": (
        "domains.ycs.ask.rag.standard.nodes.corroborate.prompts",
        "CORROBORATION_PROMPT",
    ),
    "ycs.ask.rag.fallback_answer": (
        "domains.ycs.ask.rag.standard.nodes.fallback_answer.prompts",
        "FALLBACK_PROMPT",
    ),
    "ycs.ask.rag.external_search": (
        "domains.ycs.ask.rag.standard.nodes.fallback_answer.prompts",
        "EXTERNAL_SEARCH_PROMPT",
    ),
    "ycs.ask.rag.generate": (
        "domains.ycs.ask.rag.standard.nodes.generate.prompts",
        "GENERATE_PROMPT",
    ),
    "ycs.ask.rag.hallucination": (
        "domains.ycs.ask.rag.standard.nodes.hallucination.prompts",
        "HALLUCINATION_PROMPT",
    ),
    "ycs.ask.rag.rewrite": (
        "domains.ycs.ask.rag.standard.nodes.rewrite.prompts",
        "REWRITE_PROMPT",
    ),
}
