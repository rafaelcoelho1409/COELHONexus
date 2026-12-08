"""Source extraction, processing, and index adapters for YCS ingestion."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING


if TYPE_CHECKING:
    from . import chunking, domain, embeddings, extract, indexes, runtime, transcript


__all__ = [
    "chunking",
    "domain",
    "embeddings",
    "extract",
    "indexes",
    "runtime",
    "transcript",
]


def __getattr__(name: str):
    if name in __all__:
        module = importlib.import_module(f"{__name__}.{name}")
        globals()[name] = module
        return module
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
