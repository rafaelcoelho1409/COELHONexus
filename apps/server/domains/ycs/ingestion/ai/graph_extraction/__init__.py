"""ycs/ingestion/ai/graph_extraction — Celery: full-transcript entity extraction → Neo4j.

Named `neo4j_task/` (not `neo4j/`) to avoid colliding with the `neo4j`
Python package — `from domains.ycs.neo4j import ...` would otherwise
shadow `from neo4j import ...`.

`task.py` is excluded from this eager chain (§8 Exception 1 —
`import infra.celery.service` (use `infra.celery.service.app`) at module level); reach it via a direct
`from domains.ycs.ingestion.ai.graph_extraction.task import ingest_to_neo4j`."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from . import documents, entities, params, service


__all__ = ["documents", "entities", "params", "service"]


def __getattr__(name: str):
    if name in __all__:
        module = importlib.import_module(f"{__name__}.{name}")
        globals()[name] = module
        return module
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
