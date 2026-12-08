"""Model limits for YCS Ask question contextualization."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ModelConfig:
    max_output_tokens: int = 500
    max_retries: int = 0
    temperature: float = 0.0


MODEL = ModelConfig()
