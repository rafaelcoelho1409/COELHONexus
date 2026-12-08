"""Regular expressions used by BD Ask answer formatting."""

from __future__ import annotations

import re


INLINE_CITATION_RE = re.compile(
    r"\[(?:Page:\s*\d+|Source:\s*[^\]]+)\]",
    re.IGNORECASE,
)

INLINE_EVIDENCE_IDS_RE = re.compile(
    r"(?:\(\s*(?P<parenthesized>(?:(?:qdrant|elasticsearch|neo4j|external):[A-Za-z0-9_.:-]+)"
    r"(?:\s*,\s*(?:qdrant|elasticsearch|neo4j|external):[A-Za-z0-9_.:-]+)*)\s*\)"
    r"|\[\[\s*(?P<bracketed>(?:(?:qdrant|elasticsearch|neo4j|external):[A-Za-z0-9_.:-]+)"
    r"(?:\s*,\s*(?:qdrant|elasticsearch|neo4j|external):[A-Za-z0-9_.:-]+)*)\s*\]\])",
    re.IGNORECASE,
)
