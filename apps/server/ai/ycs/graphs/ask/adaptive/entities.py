"""Runtime dependencies for one YCS Ask graph invocation."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen = True, slots = True)
class AskContext:
    retriever: Any
    grader: Any
    model: Any
    fast_model: Any | None = None
    neo4j_graph: Any | None = None
    checkpointer: Any | None = None
