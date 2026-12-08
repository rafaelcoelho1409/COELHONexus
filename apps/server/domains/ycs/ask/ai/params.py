"""Retry policy for YCS Ask model calls."""

from __future__ import annotations
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RetryConfig:
    transient_error_substrings: tuple[str, ...] = (
        "timeout",
        "timed out",
        "connection",
        "connect",
        "reset by peer",
        "connection closed",
        "connection refused",
        "unreachable",
        "temporarily unavailable",
        "service unavailable",
        "internal error",
        "overloaded",
    )
    non_transient_error_substrings: tuple[str, ...] = (
        "429",
        "rate limit",
        "ratelimit",
        "quota",
        "throttle",
        "resource exhausted",
        "permission",
        "unauthorized",
        "forbidden",
        "invalid api key",
        "not found",
        "context length",
        "maximum context",
        "content filter",
        "moderation",
    )
    wait_base_s: float = 2.0
    max_wait_s: float = 5.0


RETRY = RetryConfig()
