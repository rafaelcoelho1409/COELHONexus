"""Runtime dependencies for one adaptive YCS Ask graph invocation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class AskRuntime:
    graph: Any
    context: Any
