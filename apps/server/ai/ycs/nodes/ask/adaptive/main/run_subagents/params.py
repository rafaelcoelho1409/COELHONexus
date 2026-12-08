"""Concurrency and deadlines for YCS deep evidence fan-out."""

from __future__ import annotations


SUBAGENT_CONCURRENCY = 5
DEEP_EVIDENCE_RETRIEVE_TIMEOUT_S = 90.0
DEEP_EVIDENCE_FANOUT_DEADLINE_S = 120.0
DEEP_EVIDENCE_MAX_CITATIONS = 4
