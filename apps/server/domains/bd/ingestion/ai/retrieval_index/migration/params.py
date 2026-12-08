"""Operational settings for Book Distiller embedding migrations."""

STATE_TTL_S = 30 * 24 * 60 * 60
# Stable Celery ID, independent of the Python module path.
TASK_NAME = "coelhonexus.bd.ingestion.indexing.reembed_books"
BOOK_CONCURRENCY = 8
