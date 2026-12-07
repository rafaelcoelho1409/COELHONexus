"""Model limits for YCS Ask answer generation."""
from dataclasses import dataclass


@dataclass(frozen = True, slots = True)
class ModelConfig:
    timeout_s: float = 600.0
    max_output_tokens: int = 4096
    max_retries: int = 0
    temperature: float = 0.0


MODEL = ModelConfig()
