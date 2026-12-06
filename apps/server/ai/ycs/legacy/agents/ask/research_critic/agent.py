"""DeepAgent construction for the YCS evidence-grounding critic."""
from __future__ import annotations

from deepagents import (
    FilesystemPermission,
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

import domains

from .... import agents, middlewares, prompts
from . import config, params, schemas


def research_critic(model = None):
    """Build the configured tool-free DeepAgent for answer grounding."""
    if model is None:
        model = domains.settings.chat.service.build_chat_model(
            max_tokens = config.MODEL.max_output_tokens,
            temperature = config.MODEL.temperature,
            max_retries = config.MODEL.max_retries,
            rotator_task = params.ROTATOR_TASK,
        )
    model_name = getattr(model, "model_name", None)
    if not isinstance(model_name, str) or not model_name or ":" in model_name:
        raise ValueError("the YCS research critic requires a named configured model")
    if not isinstance(model, ChatOpenAI):
        raise TypeError("the YCS research critic requires the configured ChatOpenAI model")

    key = f"openai:{model_name}"
    harness_profiles._HARNESS_PROFILES.pop(key, None)
    register_harness_profile(
        key,
        HarnessProfile(
            base_system_prompt = "",
            general_purpose_subagent = GeneralPurposeSubagentProfile(enabled = False),
        ),
    )
    schema = schemas.CriticAssessment
    agent = create_deep_agent(
        model = model,
        tools = [],
        system_prompt = prompts.service.get_system_prompt(
            "ycs.ask.research_critic",
            prompts.ask.research_critic.prompts.SYSTEM_PROMPT,
        ),
        response_format = ToolStrategy(schema = schema, handle_errors = False),
        middleware = [
            ModelCallLimitMiddleware(
                run_limit = params.MAX_MODEL_CALLS,
                exit_behavior = "end",
            ),
            middlewares.middleware.CapacityWaitMiddleware(),
            middlewares.middleware.ToolAllowlistMiddleware(frozenset({schema.__name__})),
        ],
        permissions = [
            FilesystemPermission(
                operations = ["read"], 
                paths = ["/**"], 
                mode = "deny"),
            FilesystemPermission(
                operations = ["write"], 
                paths = ["/**"], 
                mode = "deny"),
        ],
        backend = StateBackend(),
        name = "ycs_ask_research_critic",
    )
    tool_node = agent.nodes.get("tools")
    available_tools = getattr(getattr(tool_node, "bound", None), "_tools_by_name", None)
    allowed_tools = agents.params.STACK_TOOLS | {schema.__name__}
    if not isinstance(available_tools, dict) or set(available_tools) - allowed_tools:
        raise RuntimeError("DeepAgents exposed an unreviewed tool to the YCS research critic")
    return agent
