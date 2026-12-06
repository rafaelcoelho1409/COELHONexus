"""DeepAgent construction for the second reader of judgement-call page findings."""
from __future__ import annotations
import domains
from . import config, params
from ... import schemas
from .... import middlewares, prompts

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


def finding_verifier(model = None):
    """Build the configured DeepAgent that confirms or dismisses a few auditor findings."""
    if model is None:
        model = domains.settings.chat.service.build_chat_model(
            max_tokens = config.MODEL.max_output_tokens,
            temperature = config.MODEL.temperature,
            max_retries = config.MODEL.max_retries,
            rotator_task = params.ROTATOR_TASK,
        )
    model_name = getattr(model, "model_name", None)
    if not isinstance(model_name, str) or not model_name or ":" in model_name:
        raise ValueError("the finding verifier requires a named Rotator model")
    if not isinstance(model, ChatOpenAI):
        raise TypeError("the finding verifier must use the COELHO Rotator ChatOpenAI model")

    # Deep Agents keys the harness profile by model and registrations are additive: clear this model's key, so nothing registered
    # before (by another role or other code in the process) hides tools from this agent.
    key = f"openai:{model_name}"
    harness_profiles._HARNESS_PROFILES.pop(key, None)
    register_harness_profile(
        key,
        HarnessProfile(
            base_system_prompt = "",
            general_purpose_subagent = GeneralPurposeSubagentProfile(enabled = False),
        ),
    )
    agent = create_deep_agent(
        model = model,
        tools = [],
        system_prompt = prompts.ingestion.finding_verifier.prompts.get_system_prompt(),
        middleware = [
            middlewares.middleware.ToolAllowlistMiddleware(frozenset()), 
            ModelCallLimitMiddleware(
                run_limit = domains.bd.ingestion.ai.params.AGENT_MODEL_CALL_LIMIT,
                exit_behavior = "end",
        )],
        response_format = schemas.FindingCheckBatch,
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
        name = "bd_finding_verifier",
    )
    tool_node = agent.nodes.get("tools")
    available_tools = getattr(getattr(tool_node, "bound", None), "_tools_by_name", None)
    error_message = "DeepAgents exposed an unreviewed tool to the finding verifier"
    if not isinstance(available_tools, dict):
        raise TypeError(error_message)
    if set(available_tools) - params.EXCLUDED_TOOLS - params.INERT_TOOLS:
        raise RuntimeError(error_message)
    return agent
