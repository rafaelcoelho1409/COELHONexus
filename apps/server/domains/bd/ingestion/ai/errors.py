"""Errors raised by the BD ingestion AI workflow."""


class _InterruptedRunError(RuntimeError):
    """An Agentic AI worker stopped while its persisted run was still active."""
