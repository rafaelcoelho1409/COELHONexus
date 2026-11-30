"""Structured model boundary for book-scoped BD Ask research planning."""
from __future__ import annotations

import domains
from . import config, params
from .... import agents, prompts, skills

from langchain_openai import ChatOpenAI


def planner(model = None):
    """Build the configured, single-call research planner."""
    if model is None:
        model = domains.settings.chat.service.build_chat_model(
            max_tokens = config.MODEL.max_output_tokens,
            temperature = config.MODEL.temperature,
            max_retries = config.MODEL.max_retries,
            rotator_task = params.ROTATOR_TASK,
        )
    model_name = getattr(model, "model_name", None)
    if not isinstance(model_name, str) or not model_name or ":" in model_name:
        raise ValueError("the BD Ask planner requires a named Rotator model")
    if not isinstance(model, ChatOpenAI):
        raise TypeError("the BD Ask planner must use the configured ChatOpenAI model")

    return agents.ask.service.build_structured_runnable(
        model,
        agents.ask.schemas.AskPlan,
        (
            f"{prompts.ask.planner.prompts.SYSTEM_PROMPT}\n\n"
            f"Operational skill:\n{skills.service.prompt_for('ask_planner')}"
        ),
    )
