"""Search-index adapters used by YCS ingestion."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING


if TYPE_CHECKING:
    from . import elasticsearch_index, neo4j_index, qdrant_index


__all__ = ["elasticsearch_index", "neo4j_index", "qdrant_index"]


def __getattr__(name: str):
    if name in __all__:
        module = importlib.import_module(f"{__name__}.{name}")
        globals()[name] = module
        return module
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
