"""Publicly safe errors for BD Agentic RAG run failures."""

from __future__ import annotations


class EmbeddingPreflightError(RuntimeError):
    """The configured embedding endpoint could not be validated before indexing."""


class StoreIndexingIncompleteError(RuntimeError):
    """One or more independent retrieval stores failed to finish indexing."""

    def __init__(self, nodes: list[str]):
        self.nodes = tuple(nodes)
        super().__init__(
            f"retrieval store nodes did not complete: {', '.join(self.nodes)}"
        )
