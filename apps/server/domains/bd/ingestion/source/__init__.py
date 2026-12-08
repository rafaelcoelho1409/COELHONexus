"""Book sources: extraction artifacts and retrieval-index source adapters."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING


if TYPE_CHECKING:
    from . import (
        chunking,
        errors,
        extract,
        index_storage,
        indexes,
        outline,
        params,
        pin_sources,
        retrieval,
        runtime,
        storage,
    )


__all__ = [
    "chunking",
    "errors",
    "extract",
    "index_storage",
    "indexes",
    "outline",
    "params",
    "pin_sources",
    "retrieval",
    "runtime",
    "storage",
]


def __getattr__(name: str):
    if name in __all__:
        module = importlib.import_module(f"{__name__}.{name}")
        globals()[name] = module
        return module
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
