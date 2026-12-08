"""DeepAgent construction for chapter-focused Distill web search."""

from __future__ import annotations
import domains
from . import config, params
from .... import middlewares, prompts, skills, tools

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


def web_search_retriever(model=None):
    """Build the bounded Search MCP agent that plans one high-value chapter query."""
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
        raise ValueError("the web search retriever requires a named Rotator model")
    if not isinstance(model, ChatOpenAI):
        raise TypeError(
            "the web search retriever must use the COELHO Rotator ChatOpenAI model"
        )

    # Clear this model's harness profile so registrations from other roles cannot alter its tools.
    key = f"openai:{model_name}"
    harness_profiles._HARNESS_PROFILES.pop(key, None)
    register_harness_profile(
        key,
        HarnessProfile(
            base_system_prompt="",
            general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False),
        ),
    )
    search_tool = tools.web_search.tools.search_mcp_web
    schema = domains.bd.distill.ai.schemas.SearchResultSelectionOutput
    allowed_tools = frozenset({search_tool.name, schema.__name__})
    agent = create_deep_agent(
        model=model,
        tools=[search_tool],
        context_schema=tools.web_search.entities.SearchSession,
        system_prompt=prompts.distill.web_search_retriever.prompts.get_system_prompt(),
        middleware=[
            middlewares.middleware.ToolAllowlistMiddleware(
                allowed_tools | skills.params.ALLOWED_TOOL_NAMES,
            ),
            ModelCallLimitMiddleware(
                run_limit=params.MAX_MODEL_CALLS,
                exit_behavior="end",
            ),
        ],
        response_format=ToolStrategy(schema=schema, handle_errors=False),
        skills=[skills.domain.source_for("distill_web_search_retriever")],
        permissions=skills.service.permissions_for("distill_web_search_retriever"),
        backend=StateBackend(),
        name="bd_distill_web_search_retriever",
    )
    tool_node = agent.nodes.get("tools")
    available_tools = getattr(getattr(tool_node, "bound", None), "_tools_by_name", None)
    error_message = "DeepAgents exposed an unreviewed tool to the web search retriever"
    if not isinstance(available_tools, dict):
        raise TypeError(error_message)
    if search_tool.name not in available_tools:
        raise RuntimeError(
            f"DeepAgents did not expose {search_tool.name} to the web search retriever"
        )
    unreviewed_tools = set(available_tools) - (
        params.DEFAULT_TOOL_NAMES | allowed_tools
    )
    if unreviewed_tools:
        raise RuntimeError(f"{error_message}: {', '.join(sorted(unreviewed_tools))}")
    return agent
