"""Pure helpers for parsing adaptive YCS Ask model output."""
from __future__ import annotations
from ......agents.ask import messages

from typing import Any, TypeVar

from json_repair import loads as json_repair_loads
from pydantic import BaseModel


_ModelT = TypeVar("_ModelT", bound=BaseModel)


def parse_json_model_output(text: Any, model_cls: type[_ModelT]) -> _ModelT:
    """Parse model output into the requested Pydantic schema."""
    cleaned = messages.strip_think_tags(text)
    payload = json_repair_loads(cleaned)
    if not isinstance(payload, dict):
        raise ValueError(
            f"expected JSON object for {model_cls.__name__}, got "
            f"{type(payload).__name__}"
        )
    return model_cls.model_validate(payload)
