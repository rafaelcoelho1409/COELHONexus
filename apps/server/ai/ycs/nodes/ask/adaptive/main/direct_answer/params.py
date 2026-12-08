"""YCS direct-answer time limit."""

from __future__ import annotations
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class DirectAnswerConfig:
    timeout_s: float = 90.0
    hedge_after_s: float = 20.0
    max_invokes: int = 3
    backoff_s: tuple[float, ...] = (2.0, 5.0)


DIRECT_ANSWER = DirectAnswerConfig()
