"""Pure helpers for adaptive YCS Ask model inputs and outputs."""

from __future__ import annotations
from . import params

import re
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.messages.utils import count_tokens_approximately, trim_messages
from json_repair import loads as json_repair_loads
from pydantic import BaseModel


_THINK_TAG_RE = re.compile(r"<think>[\s\S]*?</think>\s*")


def history_to_messages(history: list[dict] | None) -> list[BaseMessage]:
    """Project conversation rows into bounded LangChain history messages."""
    if not history:
        return []
    rows = history[-params.HISTORY_MESSAGES_CAP :]
    history_messages: list[BaseMessage] = []
    for row in rows:
        question = (row.get("question") or "").strip()
        answer = (row.get("answer") or "").strip()[: params.HISTORY_ANSWER_CHARS_CAP]
        if question:
            history_messages.append(HumanMessage(content=question))
        if answer:
            history_messages.append(AIMessage(content=answer))
    if not history_messages:
        return history_messages
    return trim_messages(
        history_messages,
        strategy="last",
        token_counter=count_tokens_approximately,
        max_tokens=params.HISTORY_MAX_TOKENS,
        start_on="human",
    )


def strip_think_tags(text: Any) -> str:
    """Remove reasoning blocks and tags from supported model output shapes."""
    if text is None:
        return ""
    content_blocks = getattr(text, "content_blocks", None)
    if isinstance(content_blocks, list):
        parts: list[str] = []
        for block in content_blocks:
            if not isinstance(block, dict):
                continue
            block_type = block.get("type")
            if block_type in ("thinking", "reasoning"):
                continue
            if block_type == "non_standard":
                nested = block.get("value")
                if isinstance(nested, dict) and nested.get("type") in (
                    "thinking",
                    "reasoning",
                ):
                    continue
            if isinstance(block.get("text"), str):
                parts.append(block["text"])
        if parts or content_blocks:
            text = "".join(parts) if parts else ""
            text = _THINK_TAG_RE.sub("", text)
            if "</think>" in text:
                text = text.rsplit("</think>", 1)[-1]
            return text.strip()
    raw_content = getattr(text, "content", None)
    if isinstance(raw_content, (str, list)):
        text = raw_content
    if isinstance(text, list):
        parts = []
        for block in text:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                if block.get("type") in ("thinking", "reasoning"):
                    continue
                if isinstance(block.get("text"), str):
                    parts.append(block["text"])
        text = "".join(parts)
    elif not isinstance(text, str):
        text = str(text)
    text = _THINK_TAG_RE.sub("", text)
    if "</think>" in text:
        text = text.rsplit("</think>", 1)[-1]
    return text.strip()


def parse_json_model_output[ModelT: BaseModel](
    text: Any, model_cls: type[ModelT]
) -> ModelT:
    """Parse model output into the requested Pydantic schema."""
    cleaned = strip_think_tags(text)
    payload = json_repair_loads(cleaned)
    if not isinstance(payload, dict):
        raise TypeError(
            f"expected JSON object for {model_cls.__name__}, got "
            f"{type(payload).__name__}"
        )
    return model_cls.model_validate(payload)
