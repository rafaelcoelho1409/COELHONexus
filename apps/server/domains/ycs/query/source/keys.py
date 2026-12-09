"""ycs/query keys — Valkey schema-cache key pattern + Postgres history table."""

from __future__ import annotations

SCHEMA_KEY = "coelhonexus:ycs:query:schema:{backend}:v4"


HISTORY_TABLE_NAME = "ycs_query_history"
