"""DeepAgent construction for compact whole-book synthesis."""
from __future__ import annotations
import domains
from . import config, entities, params
from .... import middlewares, prompts, skills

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


def book_synthesizer(model = None) -> entities.BookSynthesizer:
    """Build bounded structured and JSON-text DeepAgents for book synthesis."""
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
        raise ValueError("the book synthesizer requires a named Rotator model")
    if not isinstance(model, ChatOpenAI):
        raise TypeError("the book synthesizer must use the COELHO Rotator ChatOpenAI model")

    # Clear this model's harness profile so registrations from other roles cannot alter its tools.
    key = f"openai:{model_name}"
    harness_profiles._HARNESS_PROFILES.pop(key, None)
    register_harness_profile(
        key,
        HarnessProfile(
            base_system_prompt = "",
            general_purpose_subagent = GeneralPurposeSubagentProfile(enabled = False),
        ),
    )
    skill_files = skills.service.files_for("distill_book_synthesizer")
    skill_path = f"{skills.domain.source_for('distill_book_synthesizer')}SKILL.md"
    skill_data = skill_files.get(skill_path)
    skill_content = skill_data.get("content") if isinstance(skill_data, dict) else None
    if not isinstance(skill_content, str) or not skill_content.strip():
        raise FileNotFoundError("the book synthesizer skill has no readable SKILL.md")
    system_prompt = (
        f"{prompts.distill.book_synthesizer.prompts.get_system_prompt()}"
        f"\n\nWhole-book synthesis skill:\n{skill_content}"
    )
    schema = domains.bd.distill.ai.schemas.BookSynthesisOutput
    structured = create_deep_agent(
        model = model,
        tools = [],
        system_prompt = system_prompt,
        middleware = [
            middlewares.middleware.ToolAllowlistMiddleware(frozenset({schema.__name__})),
            ModelCallLimitMiddleware(
                run_limit = params.MAX_MODEL_CALLS,
                exit_behavior = "end",
            ),
        ],
        response_format = ToolStrategy(schema = schema, handle_errors = True),
        skills = [],
        permissions = [],
        backend = StateBackend(),
        name = "bd_book_synthesizer",
    )
    text_fallback = create_deep_agent(
        model = model,
        tools = [],
        system_prompt = system_prompt,
        middleware = [
            middlewares.middleware.ToolAllowlistMiddleware(frozenset()),
            ModelCallLimitMiddleware(
                run_limit = params.MAX_MODEL_CALLS,
                exit_behavior = "end",
            ),
        ],
        response_format = None,
        skills = [],
        permissions = [],
        backend = StateBackend(),
        name = "bd_book_synthesizer_json_fallback",
    )
    for agent, name in (
        (structured, "bd_book_synthesizer"),
        (text_fallback, "bd_book_synthesizer_json_fallback"),
    ):
        tool_node = agent.nodes.get("tools")
        available_tools = getattr(getattr(tool_node, "bound", None), "_tools_by_name", None)
        error_message = f"DeepAgents exposed an unreviewed tool to {name}"
        if not isinstance(available_tools, dict):
            raise TypeError(error_message)
        unreviewed_tools = set(available_tools) - (
            params.DEFAULT_TOOL_NAMES | skills.params.ALLOWED_TOOL_NAMES
        )
        if unreviewed_tools:
            raise RuntimeError(f"{error_message}: {', '.join(sorted(unreviewed_tools))}")
    return entities.BookSynthesizer(
        structured = structured,
        text_fallback = text_fallback,
    )
