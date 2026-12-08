"""Limits and tuning values for YCS Ask retrieval and fusion."""

from __future__ import annotations

import math
import os


ES_DEFAULT_TOP_K = 10
QDRANT_DEFAULT_TOP_K = 10
NEO4J_DEFAULT_TOP_K = 10
DEFAULT_TOP_K = 10
MAX_QUERY_CHARS = 1_000
CORPUS_WIDE_CANDIDATE_MULTIPLIER = 3
MAX_QUERY_EXCERPT_CHARS = 1_400
MAX_EXTRACTED_ENTITIES = 12
MAX_RELEVANT_ENTITY_HINTS = 24
MAX_ENTITY_NAME_CHARS = 120

ENTITY_GENERIC_TERMS = frozenset(
    [
        "a",
        "an",
        "across",
        "all",
        "also",
        "any",
        "are",
        "as",
        "at",
        "answer",
        "answers",
        "be",
        "by",
        "common",
        "compare",
        "comparison",
        "content",
        "contradiction",
        "contradictions",
        "cover",
        "covers",
        "discuss",
        "discussed",
        "different",
        "do",
        "evidence",
        "example",
        "examples",
        "cited",
        "observation",
        "observations",
        "support",
        "supporting",
        "search",
        "searches",
        "query",
        "queries",
        "facet",
        "facets",
        "research",
        "for",
        "from",
        "how",
        "in",
        "inconsistency",
        "inconsistencies",
        "key",
        "main",
        "message",
        "messages",
        "most",
        "of",
        "on",
        "or",
        "pattern",
        "patterns",
        "recurring",
        "theme",
        "themes",
        "the",
        "there",
        "relationship",
        "relationships",
        "these",
        "they",
        "their",
        "this",
        "through",
        "terms",
        "term",
        "takeaway",
        "takeaways",
        "to",
        "topic",
        "topics",
        "what",
        "which",
        "who",
        "why",
        "with",
        "video",
        "videos",
        "transcript",
        "transcripts",
        "question",
        "thought",
        "conteudo",
        "conteudos",
        "tema",
        "temas",
        "tematica",
        "tematicas",
        "topico",
        "topicos",
        "assunto",
        "assuntos",
        "padrao",
        "padroes",
        "video",
        "videos",
        "transcricao",
        "transcricoes",
        "pergunta",
        "perguntas",
        "resposta",
        "respostas",
        "todos",
        "todas",
        "principais",
        "discutidos",
        "discutidas",
        "entre",
        "sobre",
        "quais",
        "como",
        "recorrente",
        "recorrentes",
        "contradicao",
        "contradicoes",
        "inconsistencias",
        "comparar",
        "comparacao",
        "comuns",
        "mensagens",
        "recorrencia",
    ]
)

CORPUS_WIDE_QUERY_PHRASES = (
    "all videos",
    "all the videos",
    "across all videos",
    "across the videos",
    "across every video",
    "entire video library",
    "whole video library",
    "all transcripts",
    "across all transcripts",
    "em todos os vídeos",
    "em todos os videos",
    "todos os vídeos",
    "todos os videos",
    "ao longo dos vídeos",
    "ao longo dos videos",
)
CHANNEL_COMPARISON_QUERY_PHRASES = (
    "each channel",
    "both channels",
    "all channels",
    "across channels",
    "across the channels",
    "compare channels",
    "compare the channels",
    "channel by channel",
    "per channel",
)


def _env_int(name: str, default: int, *, minimum: int = 0) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default
    return value if value >= minimum else default


def _env_weight(name: str, default: float) -> float:
    try:
        value = float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default
    return value if math.isfinite(value) and value >= 0 else default


# Mirror BD Ask's weighted RRF defaults while keeping YCS tuning independent.
RRF_RANK_CONSTANT = _env_int("YCS_ASK_RRF_K", 60)
RRF_SOURCE_ORDER = ("elasticsearch", "qdrant", "neo4j")
RRF_SOURCE_WEIGHTS = {
    source: _env_weight(f"YCS_ASK_RRF_WEIGHT_{source.upper()}", 1.0)
    for source in RRF_SOURCE_ORDER
}
RRF_MAX_DOCUMENTS = 500
QUERY_DIVERSITY_DEPTH = 4
RERANK_CANDIDATE_COUNT = _env_int("YCS_ASK_RERANK_CANDIDATE_COUNT", 30, minimum=1)

# 2026-09-16: entity-inventory hint for the Neo4j extractor
# (`retriever/service.py::fetch_entity_inventory`). The inventory feeds the
# extraction prompt with the graph's real surface forms so the LLM emits
# names that actually exist instead of guessing spellings.
# 500 ids ≈ a few KB of prompt — negligible next to a transcript-backed
# call, and the graph is small enough that truncation rarely bites; when
# it does, the exact->CONTAINS tiers still catch the rest. 10-min TTL:
# fresh enough after ingestion runs, cheap enough per query (one indexed
# scan per worker per 10 min, not per request).
INVENTORY_MAX_IDS = 500
INVENTORY_TTL_S = 600
