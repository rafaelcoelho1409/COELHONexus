"""Operational settings for Book Distiller embedding migrations."""

STATE_TTL_S = 30 * 24 * 60 * 60
# Keep the registered task ID stable while the worker module lives under `ingestion.ai`.
TASK_NAME = "domains.bd.ingestion.retrieval_index.migration.task.reembed_books"
BOOK_CONCURRENCY = 8
