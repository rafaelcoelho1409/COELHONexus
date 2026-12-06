"""DeepAgent construction for read-only BD query drafting."""
from __future__ import annotations
import domains
from . import config, params
from .... import middlewares, prompts, tools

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
from langchain_openai import ChatOpenAI


def query_agent(model = None):
    """Build the configured schema-aware DeepAgent for drafting BD store queries."""
    if model is None:
        model = domains.settings.chat.service.build_chat_model(
            timeout_s = config.MODEL.timeout_s,
            max_tokens = config.MODEL.max_output_tokens,
            temperature = config.MODEL.temperature,
            max_retries = config.MODEL.max_retries,
            rotator_task = params.ROTATOR_TASK,
        )
    model_name = getattr(model, "model_name", None)
    if not isinstance(model_name, str) or not model_name or ":" in model_name:
        raise ValueError("the BD Query agent requires a named Rotator model")
    if not isinstance(model, ChatOpenAI):
        raise TypeError("the BD Query agent must use the configured ChatOpenAI model")

    key = f"openai:{model_name}"
    harness_profiles._HARNESS_PROFILES.pop(key, None)
    register_harness_profile(
        key,
        HarnessProfile(
            base_system_prompt = "",
            general_purpose_subagent = GeneralPurposeSubagentProfile(enabled = False),
        ),
    )
    query_tools = [
        tools.query.tools.bd_query_get_schema,
        tools.query.tools.bd_query_validate,
    ]
    allowed_tools = frozenset(tool.name for tool in query_tools)
    agent = create_deep_agent(
        model = model,
        tools = query_tools,
        context_schema = tools.query.entities.QuerySession,
        system_prompt = prompts.query.prompts.get_system_prompt(),
        middleware = [
            middlewares.middleware.ToolAllowlistMiddleware(allowed_tools),
            ModelCallLimitMiddleware(
                run_limit = params.MAX_MODEL_CALLS,
                exit_behavior = "end",
            ),
        ],
        permissions = [
            FilesystemPermission(
                operations = ["read"],
                paths = ["/**"],
                mode = "deny",
            ),
            FilesystemPermission(
                operations = ["write"],
                paths = ["/**"],
                mode = "deny",
            ),
        ],
        backend = StateBackend(),
        name = "bd_query_agent",
    )
    tool_node = agent.nodes.get("tools")
    available_tools = getattr(getattr(tool_node, "bound", None), "_tools_by_name", None)
    error_message = "DeepAgents exposed an unreviewed tool to the BD Query drafter"
    if not isinstance(available_tools, dict):
        raise TypeError(error_message)
    missing_tools = allowed_tools - set(available_tools)
    if missing_tools:
        raise RuntimeError(
            f"DeepAgents did not expose the BD Query tools: {', '.join(sorted(missing_tools))}"
        )
    unreviewed_tools = (
        set(available_tools) - params.EXCLUDED_TOOLS - allowed_tools - {"read_file"}
    )
    if unreviewed_tools:
        raise RuntimeError(f"{error_message}: {', '.join(sorted(unreviewed_tools))}")
    return agent
