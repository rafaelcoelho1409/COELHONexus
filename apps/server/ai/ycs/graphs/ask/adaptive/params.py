"""Bounded control-flow limits for YCS Adaptive Ask."""

MAX_RETRIEVAL_RETRIES = 1
# Deep mode searches the original question plus up to five distinct facets.
MAX_RESEARCH_SUB_QUESTIONS = 5
MAX_RESEARCH_QUESTIONS = MAX_RESEARCH_SUB_QUESTIONS + 1
# Keep evidence-rewrite expansion at its existing bound; it is separate from the initial Deep plan.
MAX_REWRITE_QUERIES = 4
RECURSION_LIMIT = 30
HEARTBEAT_INTERVAL_S = 5.0
