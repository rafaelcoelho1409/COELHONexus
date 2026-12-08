"""chat errors — module exception classes (subclass builtins so generic
`except TimeoutError` / `except RuntimeError` callers keep working)."""

from __future__ import annotations


class ChatError(RuntimeError):
    """Base for chat-endpoint failures (auth, server 5xx, SDK missing)."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        response: object | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.response = response


class ChatTimeoutError(TimeoutError):
    """Hard wall-clock backstop fired — the call exceeded timeout_s + margin."""


class ChatAdmissionTimeoutError(RuntimeError):
    """The shared LLM admission queue stayed full beyond its configured bound."""
