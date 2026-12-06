"""Runtime dependencies for the processed-book retrieval graph."""
from __future__ import annotations
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from ...storage import ObjectStorage


ProgressReporter = Callable[[str, str, dict[str, Any] | None], Awaitable[None]]
CancelCheck = Callable[[], Awaitable[bool]]


@dataclass(frozen = True, slots = True)
class ProcessedBookIndexDependencies:
    """Services required by nodes that index an immutable processed-book revision."""

    storage: ObjectStorage
    graph_extractor: Any
    progress_callback: ProgressReporter
    cancel_check: CancelCheck
    embedding_model: str | None = None
    embedding_dimensions: int | None = None
