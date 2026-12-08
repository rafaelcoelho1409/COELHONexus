"""Model limits for YCS Ask direct answers."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ModelConfig:
    timeout_s: float = 90.0
    max_output_tokens: int = 800
    max_retries: int = 0
    temperature: float = 0.2


MODEL = ModelConfig()
