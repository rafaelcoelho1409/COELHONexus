"""Configuration for Ask's indexed-book retrieval subgraph."""

import os


# Deep planning allows the original question plus up to five evidence facets.
MAX_QUERIES = 6
MAX_QUERY_CHARS = 1000
SOURCE_ORDER = ("elasticsearch", "qdrant", "neo4j")
MAX_MERGED_EVIDENCE = 20
QUERY_DIVERSITY_DEPTH = 4
SOURCE_TIMEOUT_S = 100.0
RERANK_ENABLED = os.getenv("BD_ASK_RERANK_ENABLED", "1").strip().casefold() not in {
    "0",
    "false",
    "no",
    "off",
}
RERANK_CANDIDATE_COUNT = 10
RERANK_TIMEOUT_S = 12.0
RERANK_DOCUMENT_CHAR_CAP = 2000
WEB_EVIDENCE_RESERVE = 3
