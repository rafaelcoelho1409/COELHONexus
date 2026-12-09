"""Process entry surfaces (REST under ``api/``, MCP under ``mcp/``).

The entry surfaces are re-exported lazily so importing this namespace from
inside an AI tool does not load the REST and MCP applications during AI package
initialization. Callers can keep using ``entrypoints.api`` and
``entrypoints.mcp``; each surface loads on first access.
"""

from __future__ import annotations
from typing import TYPE_CHECKING
import importlib


if TYPE_CHECKING:
    from . import api, mcp


__all__ = ["api", "mcp"]


def __getattr__(name: str):
    if name in __all__:
        module = importlib.import_module(f"{__name__}.{name}")
        globals()[name] = module
        return module
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
