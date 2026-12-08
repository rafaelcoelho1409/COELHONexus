"""DeepAgent construction for YCS Ask intent and retrieval classification."""

from __future__ import annotations
import domains
from . import config, params
from .... import agents, middlewares

from deepagents import (
    GeneralPurposeSubagentProfile,
    HarnessProfile,
    create_deep_agent,
    register_harness_profile,
)
from deepagents.backends import StateBackend
from deepagents.profiles.harness import harness_profiles
from langchain.agents.middleware import ModelCallLimitMiddleware
from langchain.agents.structured_output import ToolStrategy
from langchain_openai import ChatOpenAI


def query_classifier(model=None, *, system_prompt: str):
    """Build a tool-free, single-call DeepAgent for query classification."""
    if model is None:
        model = domains.settings.chat.service.build_chat_model(
            max_tokens=config.MODEL.max_output_tokens,
            temperature=config.MODEL.temperature,
            max_retries=config.MODEL.max_retries,
            rotator_task=params.ROTATOR_TASK,
        )
    model_name = getattr(model, "model_name", None)
    if not isinstance(model_name, str) or not model_name or ":" in model_name:
        raise ValueError(
            "the YCS Ask query-classifier agent requires a named Rotator model"
        )
    if not isinstance(model, ChatOpenAI):
        raise TypeError(
            "the YCS Ask query-classifier agent must use the configured ChatOpenAI model"
        )
    if not system_prompt.strip():
        raise ValueError("the YCS Ask query-classifier requires a system prompt")

    key = f"openai:{model_name}"
    harness_profiles._HARNESS_PROFILES.pop(key, None)
    register_harness_profile(
        key,
        HarnessProfile(
            base_system_prompt="",
            general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False),
        ),
    )
    schema = agents.ask.schemas.QueryClassification
    classifier_agent = create_deep_agent(
        model=model,
        tools=[],
        system_prompt=system_prompt,
        middleware=[
            middlewares.middleware.ToolAllowlistMiddleware(
                frozenset({schema.__name__}),
            ),
            ModelCallLimitMiddleware(
                run_limit=params.MAX_MODEL_CALLS,
                exit_behavior="end",
            ),
        ],
        response_format=ToolStrategy(schema=schema, handle_errors=False),
        backend=StateBackend(),
        name="ycs_ask_query_classifier",
    )
    tool_node = classifier_agent.nodes.get("tools")
    available_tools = getattr(getattr(tool_node, "bound", None), "_tools_by_name", None)
    error_message = "DeepAgents exposed an unreviewed tool to the YCS Ask query classifier"
    if not isinstance(available_tools, dict):
        raise TypeError(error_message)
    unreviewed_tools = set(available_tools) - {schema.__name__}
    if unreviewed_tools:
        raise RuntimeError(f"{error_message}: {', '.join(sorted(unreviewed_tools))}")
    return classifier_agent
