"""Limits and workflow identifiers for agentic Book Distiller ingestion."""

from __future__ import annotations

PAGE_AUDIT_CONCURRENCY = 8
PAGE_REPAIR_CONCURRENCY = 8
MAX_METADATA_SOURCE_PAGES = 3
MAX_METADATA_SOURCE_CHARS = 12000
MAX_PAGE_MARKDOWN_CHARS = 30000
REPAIR_CONTEXT_CHARS_PER_ISSUE = 1800
MAX_REPAIR_CONTEXT_CHARS = 10000
AUTO_APPLY_CONFIDENCE = 0.98
VERIFIED_PATCH_MIN_CONFIDENCE = 0.9
METADATA_ACCEPT_CONFIDENCE = 0.85
# A specialist checks its patches itself (`check_patches`), so a second full attempt only covers a failed or unreadable answer.
SPECIALIST_ATTEMPTS = 2
PAGE_AUDIT_ATTEMPTS = 3
PAGE_AUDIT_RETRY_INITIAL_DELAY_S = 1.0
PAGE_AUDIT_RETRY_MAX_DELAY_S = 8.0
# LLM counters of a one-page audit run outside a book run (the auditor evaluation) are billed to this id.
PAGE_AUDIT_EVALUATION_RUN_ID = "page-audit-evaluation"
AGENT_MODEL_CALL_LIMIT = 4
# Each tool call costs one model turn: one batched check (twice, if a patch is fixed), a lookup, then the structured answer.
# 1.12 checked patches one by one and a page with eight URL repairs ran out of turns (6 pages in its first run).
SPECIALIST_MODEL_CALL_LIMIT = 8
MAX_TERM_VARIANTS = 8
MAX_TERM_CHARS = 80
EDGE_LINES_MAX = 8
EDGE_LINE_CHARS = 300
# Findings a second reader checks before they reach review: these codes are judgement calls, and so is low confidence.
VERIFIED_CODES = ("structure", "other")
VERIFY_BELOW_CONFIDENCE = 0.8
MAX_VERIFIER_CONTEXT_CHARS = 3000
# Publication check: a page may lose no more letters and digits than this (the larger of the two) between source and output.
CONTENTS_RECONCILIATION_BATCH_SIZE = 20
CONTENTS_RECONCILIATION_MIN_BATCH_SIZE = 10
AGENTIC_CANCEL_POLL_INTERVAL_SECONDS = 1.0
SOURCE_PDF_VERIFY_MAX_BYTES = 48 * 1024 * 1024
SOURCE_PAGE_IMAGE_SCALE = 1.6
SOURCE_PAGE_IMAGE_MAX_DIMENSION = 1800
SOURCE_PAGE_IMAGE_JPEG_QUALITY = 82
VISUAL_ENRICHMENT_CONCURRENCY = 4
VISUAL_FIGURE_MAX_BYTES = 8 * 1024 * 1024
VISUAL_CONTEXT_CHARS = 1600
# Stable Celery ID, independent of the Python module path.
TASK_NAME = "coelhonexus.bd.ingestion.ai.process_book"
AUTO_RUN_ID_PREFIX = "auto-"
GRAPH_NODES = (
    "audit_batch",
    "classify_content",
    "normalize_metadata",
    "plan_repairs",
    "repair_pages",
    "enrich_visuals",
    "materialize_processed_book",
    "reconcile_contents",
    "publish",
)
# Root nodes scheduled by LangGraph. Stage IDs remain in GRAPH_NODES for progress, replay, and API contracts.
LANGGRAPH_NODES = (
    "audit_batch",
    "content_repair",
    "normalize_metadata",
    "enrich_visuals",
    "book_finalization",
)
LANGGRAPH_EDGES = (
    ("audit_batch", "content_repair"),
    ("audit_batch", "normalize_metadata"),
    ("content_repair", "enrich_visuals"),
    ("normalize_metadata", "enrich_visuals"),
    ("enrich_visuals", "book_finalization"),
)
SUBGRAPH_NODE_MEMBERS = {
    "content_repair": ("classify_content", "plan_repairs", "repair_pages"),
    "book_finalization": (
        "materialize_processed_book",
        "reconcile_contents",
        "publish",
    ),
}
SUBGRAPH_BY_GRAPH_NODE = {
    graph_node: subgraph
    for subgraph, graph_nodes in SUBGRAPH_NODE_MEMBERS.items()
    for graph_node in graph_nodes
}
REPLAY_SKIPPABLE_NODES = frozenset(
    {
        *SUBGRAPH_NODE_MEMBERS["content_repair"],
        "normalize_metadata",
        *SUBGRAPH_NODE_MEMBERS["book_finalization"],
    }
)
REPLAY_PREREQUISITES = {
    "audit_batch": (),
    "classify_content": ("audit_batch",),
    "normalize_metadata": ("audit_batch",),
    "plan_repairs": ("classify_content", "normalize_metadata"),
    "repair_pages": ("plan_repairs", "normalize_metadata"),
    "enrich_visuals": ("repair_pages", "normalize_metadata"),
    "materialize_processed_book": ("enrich_visuals",),
    "reconcile_contents": ("materialize_processed_book",),
    "publish": ("reconcile_contents",),
}
REPLAY_DESCENDANTS = {
    "audit_batch": GRAPH_NODES,
    "classify_content": (
        "classify_content",
        "plan_repairs",
        "repair_pages",
        "enrich_visuals",
        "materialize_processed_book",
        "reconcile_contents",
        "publish",
    ),
    "normalize_metadata": (
        "normalize_metadata",
        "enrich_visuals",
        "materialize_processed_book",
        "reconcile_contents",
        "publish",
    ),
    "plan_repairs": (
        "plan_repairs",
        "repair_pages",
        "enrich_visuals",
        "materialize_processed_book",
        "reconcile_contents",
        "publish",
    ),
    "repair_pages": (
        "repair_pages",
        "enrich_visuals",
        "materialize_processed_book",
        "reconcile_contents",
        "publish",
    ),
    "enrich_visuals": (
        "enrich_visuals",
        "materialize_processed_book",
        "reconcile_contents",
        "publish",
    ),
    "materialize_processed_book": (
        "materialize_processed_book",
        "reconcile_contents",
        "publish",
    ),
    "reconcile_contents": ("reconcile_contents", "publish"),
    "publish": ("publish",),
}
REPLAY_LLM_COUNTER_NODES_BY_GRAPH_NODE = {
    "audit_batch": {"finding_verifier", "page_auditor"},
    "classify_content": {"content_classifier"},
    "normalize_metadata": {"metadata_normalizer"},
    "plan_repairs": set(),
    "repair_pages": {"text_patch_verifier", "text_repair", "structure_repair"},
    "enrich_visuals": {"visual_extractor"},
    "materialize_processed_book": set(),
    "reconcile_contents": set(),
    "publish": set(),
}
