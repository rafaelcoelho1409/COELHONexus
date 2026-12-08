"""DeepAgent construction for corpus-free YCS Ask replies."""

from __future__ import annotations
import domains
from . import config, params
from .... import middlewares, prompts

from deepagents import (
    GeneralPurposeSubagentProfile,
    HarnessProfile,
    create_deep_agent,
    register_harness_profile,
)
from deepagents.backends import StateBackend
from deepagents.profiles.harness import harness_profiles
from langchain.agents.middleware import ModelCallLimitMiddleware
from langchain_openai import ChatOpenAI


def direct_answerer(model=None):
    """Build the tool-free, single-call DeepAgent for conversational replies."""
    if model is None:
        model = domains.settings.chat.service.build_chat_model(
            timeout_s=config.MODEL.timeout_s,
            max_tokens=config.MODEL.max_output_tokens,
            temperature=config.MODEL.temperature,
            max_retries=config.MODEL.max_retries,
            rotator_task=params.ROTATOR_TASK,
        )
    model_name = getattr(model, "model_name", None)
    if not isinstance(model_name, str) or not model_name or ":" in model_name:
        raise ValueError(
            "the YCS Ask direct-answer agent requires a named Rotator model"
        )
    if not isinstance(model, ChatOpenAI):
        raise TypeError(
            "the YCS Ask direct-answer agent must use the configured ChatOpenAI model"
        )

    key = f"openai:{model_name}"
    harness_profiles._HARNESS_PROFILES.pop(key, None)
    register_harness_profile(
        key,
        HarnessProfile(
            base_system_prompt="",
            general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False),
        ),
    )
    answer_agent = create_deep_agent(
        model=model,
        tools=[],
        system_prompt=prompts.ask.direct_answer.prompts.get_system_prompt(),
        middleware=[
            middlewares.middleware.ToolAllowlistMiddleware(frozenset()),
            ModelCallLimitMiddleware(
                run_limit=params.MAX_MODEL_CALLS,
                exit_behavior="end",
            ),
        ],
        backend=StateBackend(),
        name="ycs_ask_direct_answer",
    )
    tool_node = answer_agent.nodes.get("tools")
    if tool_node is not None:
        available_tools = getattr(
            getattr(tool_node, "bound", None), "_tools_by_name", None
        )
        error_message = "DeepAgents exposed a tool to the YCS Ask direct-answer agent"
        if not isinstance(available_tools, dict):
            raise TypeError(error_message)
        if available_tools:
            raise RuntimeError(f"{error_message}: {', '.join(sorted(available_tools))}")
    return answer_agent
