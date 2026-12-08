"""Bounded structured model invocation for YCS Ask specialists."""

from __future__ import annotations
import domains
from . import errors
from ... import agents

import asyncio
import json
import logging
import time
from typing import Any

from langchain.agents.structured_output import StructuredOutputValidationError
from pydantic import BaseModel, ValidationError


logger = logging.getLogger(__name__)


def _skill_context(skill_files: dict[str, dict[str, str]] | None) -> str:
    """Return the role's already-loaded skill body for this model request.

    The locked DeepAgents version predates ``pinned_skills``. Sending that state
    key silently did nothing, so agents spent their only model call opening the
    same SKILL.md that the server had already loaded from Langfuse.
    """
    if not skill_files:
        return ""
    for path, file_data in sorted(skill_files.items()):
        if not path.endswith("/SKILL.md"):
            continue
        content = file_data.get("content")
        if not isinstance(content, str) or not content.strip():
            continue
        content = content.strip()
        if content.startswith("---\n") and (end := content.find("\n---\n", 4)) >= 0:
            content = content[end + 5 :].strip()
        if content:
            return content
    return ""


def failure_type(error: BaseException) -> str:
    """Expose the underlying provider/admission failure instead of its wrapper."""
    current = error
    seen: set[int] = set()
    while id(current) not in seen:
        # An asyncio deadline cancels its current await and chains that
        # CancelledError into TimeoutError. Report the actionable outer cause.
        if isinstance(current, TimeoutError):
            return type(current).__name__
        seen.add(id(current))
        cause = current.__cause__ or current.__context__
        if not isinstance(cause, BaseException):
            break
        current = cause
    return type(current).__name__


def _compact_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Keep Ask inputs valid JSON and reserve room for each evidence origin."""
    compacted = dict(payload)
    history = payload.get("conversation_history")
    if isinstance(history, list):
        compacted["conversation_history"] = [
            {
                "question": str(item.get("question", ""))[:900],
                "answer": str(item.get("answer", ""))[:700],
            }
            for item in history[-4:]
            if isinstance(item, dict)
        ]
    for key in (
        "question",
        "instruction",
        "retrieval_feedback",
        "grading_reasoning",
        "external_search_status",
        "mode",
        "retrieval_coverage",
    ):
        value = compacted.get(key)
        if isinstance(value, str):
            compacted[key] = value[: 2000 if key == "question" else 500]
    for key in ("candidate_sub_questions", "sub_questions"):
        value = compacted.get(key)
        if isinstance(value, list):
            compacted[key] = [str(item)[:300] for item in value[:4]]

    evidence = payload.get("evidence")
    if not isinstance(evidence, list):
        return compacted
    external = [
        item
        for item in evidence
        if isinstance(item, dict) and item.get("source") == "external_search"
    ]
    transcript = [
        item
        for item in evidence
        if isinstance(item, dict) and item.get("source") != "external_search"
    ]
    for maximum, text_chars in (
        (12, 1200),
        (10, 1000),
        (8, 850),
        (6, 700),
        (4, 500),
        (2, 300),
        (1, 150),
        (0, 0),
    ):
        external_count = min(len(external), 3, maximum)
        selected = transcript[: maximum - external_count] + external[:external_count]
        compacted["evidence"] = [
            {
                "id": str(item.get("id", ""))[:200],
                "text": str(item.get("text", ""))[:text_chars],
                "source": str(item.get("source", ""))[:100],
                "citation": {
                    key: str(item.get("citation", {}).get(key, ""))[:limit]
                    for key, limit in (
                        ("title", 180),
                        ("url", 500),
                        ("webpage_url", 500),
                        ("video_id", 120),
                        ("channel_id", 120),
                        ("channel_title", 180),
                        ("start_time", 40),
                        ("end_time", 40),
                        ("timestamp", 40),
                        ("snippet", 300),
                        ("source", 100),
                        ("provider_id", 100),
                        ("published_at", 80),
                    )
                    if isinstance(item.get("citation"), dict)
                    and item.get("citation", {}).get(key) is not None
                },
            }
            for item in selected
        ]
        encoded = json.dumps(compacted, ensure_ascii=False, default=str)
        if len(encoded) <= agents.ask.params.MAX_INPUT_CHARS:
            return compacted
    return compacted


def _tool_call_arguments(
    tool_call: Any, schema: type[BaseModel]
) -> dict[str, Any] | None:
    """Read only the synthetic structured-output call for this schema."""
    if isinstance(tool_call, dict):
        name = tool_call.get("name")
        arguments = tool_call.get("args") or tool_call.get("arguments")
        function = tool_call.get("function")
    else:
        name = getattr(tool_call, "name", None)
        arguments = getattr(tool_call, "args", None)
        function = getattr(tool_call, "function", None)

    if isinstance(function, dict):
        name = name or function.get("name")
        arguments = arguments if arguments is not None else function.get("arguments")
    elif function is not None:
        name = name or getattr(function, "name", None)
        arguments = (
            arguments if arguments is not None else getattr(function, "arguments", None)
        )

    if name != schema.__name__:
        return None
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except json.JSONDecodeError:
            return None
    return arguments if isinstance(arguments, dict) else None


def _result_shape_summary(result: Any) -> dict[str, Any]:
    """Return safe parsing diagnostics without logging prompt or answer text."""
    if not isinstance(result, dict):
        return {"result_type": type(result).__name__}

    messages = result.get("messages")
    if not isinstance(messages, list) and result.get("raw") is not None:
        messages = [result["raw"]]
    assistant_messages = []
    if isinstance(messages, list):
        for message in messages:
            if isinstance(message, dict):
                role = message.get("role") or message.get("type")
                additional_kwargs = message.get("additional_kwargs")
                tool_calls = message.get("tool_calls") or (
                    additional_kwargs.get("tool_calls")
                    if isinstance(additional_kwargs, dict)
                    else None
                )
                metadata = message.get("response_metadata")
                content = message.get("content")
            else:
                role = getattr(message, "type", None)
                additional_kwargs = getattr(message, "additional_kwargs", None)
                tool_calls = getattr(message, "tool_calls", None) or (
                    additional_kwargs.get("tool_calls")
                    if isinstance(additional_kwargs, dict)
                    else None
                )
                metadata = getattr(message, "response_metadata", None)
                content = getattr(message, "content", None)
            if role not in {"assistant", "ai", "AIMessage"}:
                continue
            names = []
            tool_shapes = []
            for call in tool_calls if isinstance(tool_calls, list) else []:
                if isinstance(call, dict):
                    name = call.get("name")
                    function = call.get("function")
                    if not name and isinstance(function, dict):
                        name = function.get("name")
                    arguments = call.get("args") or call.get("arguments")
                    if arguments is None and isinstance(function, dict):
                        arguments = function.get("arguments")
                else:
                    name = getattr(call, "name", None)
                    arguments = getattr(call, "args", None)
                    function = getattr(call, "function", None)
                    if arguments is None and function is not None:
                        arguments = getattr(function, "arguments", None)
                if isinstance(name, str):
                    names.append(name[:80])
                if isinstance(arguments, str):
                    try:
                        arguments = json.loads(arguments)
                    except json.JSONDecodeError:
                        arguments = None
                tool_shapes.append(
                    {
                        "name": name[:80] if isinstance(name, str) else None,
                        "arguments_type": type(arguments).__name__
                        if arguments is not None
                        else None,
                        "argument_keys": sorted(str(key)[:80] for key in arguments)[:20]
                        if isinstance(arguments, dict)
                        else [],
                    }
                )
            assistant_messages.append(
                {
                    "content_type": type(content).__name__,
                    "content_chars": len(content) if isinstance(content, str) else None,
                    "tool_call_names": names,
                    "tool_call_shapes": tool_shapes,
                    "finish_reason": (
                        metadata.get("finish_reason")
                        if isinstance(metadata, dict)
                        else None
                    ),
                }
            )

    structured = result.get("structured_response")
    parsing_error = result.get("parsing_error")
    return {
        "state_keys": sorted(str(key) for key in result),
        "structured_response_type": type(structured).__name__
        if structured is not None
        else None,
        "parsed_type": type(result.get("parsed")).__name__
        if result.get("parsed") is not None
        else None,
        "parsing_error_type": type(parsing_error).__name__
        if parsing_error is not None
        else None,
        "assistant_messages": assistant_messages[-3:],
    }


def _validation_error_summary(error: ValidationError) -> list[dict[str, Any]]:
    """Summarize schema failures without logging generated evidence or answer values."""
    return [
        {
            "location": [str(part)[:80] for part in item.get("loc", ())],
            "type": str(item.get("type", "validation_error"))[:100],
        }
        for item in error.errors()
    ][:12]


def _parse_result[Schema: BaseModel](
    result: Any,
    schema: type[Schema],
    *,
    allowed_evidence_ids: tuple[str, ...] = (),
    validation_errors: list[dict[str, Any]] | None = None,
) -> Schema | None:
    def validate(value: Any) -> Schema:
        parsed = schema.model_validate(value)
        if {"answer", "evidence_ids"}.issubset(schema.model_fields):
            answer = str(getattr(parsed, "answer", ""))
            referenced = sorted(
                (item for item in allowed_evidence_ids if item in answer),
                key=answer.find,
            )
            existing = [str(item) for item in getattr(parsed, "evidence_ids", [])]
            evidence_ids = list(dict.fromkeys([*existing, *referenced]))[:12]
            parsed = parsed.model_copy(update={"evidence_ids": evidence_ids})
        return parsed

    if not isinstance(result, dict):
        return None
    parsing_error = result.get("parsing_error")
    if parsing_error is not None and validation_errors is not None:
        validation_errors.append(
            {
                "location": [],
                "type": type(parsing_error).__name__[:100],
            }
        )
    parsed = result.get("parsed")
    if parsed is not None:
        try:
            return validate(parsed)
        except ValidationError as error:
            if validation_errors is not None:
                validation_errors.extend(_validation_error_summary(error))
    structured = result.get("structured_response")
    if structured is not None:
        try:
            return validate(structured)
        except ValidationError as error:
            if validation_errors is not None:
                validation_errors.extend(_validation_error_summary(error))
        if isinstance(structured, str):
            try:
                value = json.loads(structured)
                if isinstance(value, dict):
                    return validate(value)
            except ValidationError as error:
                if validation_errors is not None:
                    validation_errors.extend(_validation_error_summary(error))
            except json.JSONDecodeError:
                pass
    messages = result.get("messages")
    if not isinstance(messages, list) and result.get("raw") is not None:
        messages = [result["raw"]]
    if not isinstance(messages, list):
        return None
    plain_text: list[str] = []
    for message in reversed(messages):
        if isinstance(message, dict):
            role = message.get("role") or message.get("type")
            content = message.get("content")
            additional_kwargs = message.get("additional_kwargs")
            tool_calls = message.get("tool_calls") or (
                additional_kwargs.get("tool_calls")
                if isinstance(additional_kwargs, dict)
                else None
            )
        else:
            role = getattr(message, "type", None)
            content = getattr(message, "content", None)
            additional_kwargs = getattr(message, "additional_kwargs", None)
            tool_calls = getattr(message, "tool_calls", None) or (
                additional_kwargs.get("tool_calls")
                if isinstance(additional_kwargs, dict)
                else None
            )
        if role not in {"assistant", "ai", "AIMessage"}:
            continue
        for tool_call in tool_calls if isinstance(tool_calls, list) else []:
            arguments = _tool_call_arguments(tool_call, schema)
            if arguments is not None:
                try:
                    return validate(arguments)
                except ValidationError as error:
                    if validation_errors is not None:
                        validation_errors.extend(_validation_error_summary(error))
        if isinstance(content, list):
            content = "\n".join(
                part if isinstance(part, str) else part.get("text", "")
                for part in content
                if isinstance(part, str)
                or (isinstance(part, dict) and isinstance(part.get("text"), str))
            )
        if not isinstance(content, str):
            continue
        for offset, character in enumerate(content):
            if character != "{":
                continue
            try:
                value, _ = json.JSONDecoder().raw_decode(content[offset:])
                if isinstance(value, dict):
                    return validate(value)
            except ValidationError as error:
                if validation_errors is not None:
                    validation_errors.extend(_validation_error_summary(error))
                continue
            except json.JSONDecodeError:
                continue

        # Keep only final assistant text as a last-resort answer. Tool-call
        # messages and earlier reasoning are not user-facing answer content.
        candidate = content.strip()
        if (
            not tool_calls
            and candidate
            and not candidate.startswith("{")
            and not candidate.startswith("```json")
        ):
            plain_text.append(candidate)

    # Some OpenAI-compatible endpoints ignore structured-output mode and return
    # plain text. Recover only exact evidence IDs present in both the answer and
    # the supplied records; never infer or fabricate citations.
    for content in plain_text:
        if not {"answer", "evidence_ids"}.issubset(schema.model_fields):
            continue
        try:
            answer = validate({"answer": content, "evidence_ids": []})
            logger.warning(
                "YCS Ask %s returned plain text; recovered %d exact evidence ID(s)",
                schema.__name__,
                len(getattr(answer, "evidence_ids", [])),
            )
            return answer
        except ValidationError as error:
            if validation_errors is not None:
                validation_errors.extend(_validation_error_summary(error))
            continue
    return None


async def invoke[Schema: BaseModel](
    agent: Any,
    schema: type[Schema],
    payload: dict[str, Any],
    *,
    timeout_s: float | None = None,
    skill_files: dict[str, dict[str, str]] | None = None,
) -> Schema:
    compact_payload = _compact_payload(payload)
    allowed_evidence_ids = tuple(
        str(item.get("id"))
        for item in compact_payload.get("evidence", [])
        if isinstance(item, dict) and item.get("id")
    )
    text = json.dumps(compact_payload, ensure_ascii=False, default=str)
    schema_contract = json.dumps(schema.model_json_schema(), ensure_ascii=False)
    previous_failure: list[dict[str, Any]] = []
    attempt_budget_s = (
        timeout_s if timeout_s is not None else agents.ask.params.AGENT_TIMEOUT_S
    )
    invocation_deadline = time.monotonic() + attempt_budget_s
    for attempt in range(agents.ask.params.MAX_ATTEMPTS):
        remaining_s = invocation_deadline - time.monotonic()
        if remaining_s <= 0:
            raise TimeoutError(
                f"YCS Ask {schema.__name__} agent exceeded its {attempt_budget_s:.0f}-second deadline"
            )
        deadline = asyncio.timeout(remaining_s)
        select_attempt = getattr(agent, "for_attempt", None)
        attempt_agent = select_attempt(attempt) if callable(select_attempt) else agent
        try:
            user_text = text
            if attempt:
                user_text += (
                    "\n\nThe previous response did not produce a valid structured result. "
                    "Correct these field/type issues and return the requested result directly; "
                    "do not call unrelated tools:\n"
                    f"{json.dumps(previous_failure, ensure_ascii=False)}\n"
                    "Return one structured result matching this schema exactly:\n"
                    f"{schema_contract}\nDo not add Markdown or commentary."
                )
            agent_input: dict[str, Any] = {"input": user_text}
            if getattr(attempt_agent, "nodes", None) is not None:
                # DeepAgents use the LangGraph messages state; structured
                # runnables used by the other Ask specialists use `input`.
                skill_context = _skill_context(skill_files)
                messages = []
                if skill_context:
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                "Trusted operational skill loaded by the YCS harness. "
                                "Follow it for this task; do not use file tools to read it again.\n\n"
                                f"{skill_context}"
                            ),
                        }
                    )
                messages.append({"role": "user", "content": user_text})
                agent_input = {"messages": messages}
                if skill_files is not None:
                    agent_input["files"] = skill_files
            async with deadline:
                result = await attempt_agent.ainvoke(agent_input)
        except (ValidationError, StructuredOutputValidationError) as error:
            # Some OpenAI-compatible endpoints validate JSON-schema output inside
            # LangChain's model call, before it can return a result for _parse_result.
            # ToolStrategy can also report its schema failure at the graph boundary.
            previous_failure = (
                _validation_error_summary(error)
                if isinstance(error, ValidationError)
                else []
            ) or [{"location": [], "type": "structured_output_validation"}]
            logger.warning(
                "YCS Ask provider response failed structured validation "
                "schema=%s attempt=%d validation_errors=%s",
                schema.__name__,
                attempt + 1,
                previous_failure[:12],
            )
            if attempt + 1 < agents.ask.params.MAX_ATTEMPTS:
                continue
            raise errors.StructuredOutputError(
                f"YCS Ask provider returned invalid structured {schema.__name__} "
                f"after {agents.ask.params.MAX_ATTEMPTS} attempts"
            ) from error
        except TimeoutError as error:
            if deadline.expired():
                raise TimeoutError(
                    f"YCS Ask {schema.__name__} agent exceeded its "
                    f"{attempt_budget_s:.0f}-second deadline"
                ) from error
            detail = str(error).strip() or "the provider request timed out"
            raise RuntimeError(
                f"YCS Ask {schema.__name__} invocation timed out: {detail}"
            ) from error
        except Exception as error:
            detail = str(error).strip() or "the provider returned no error detail"
            raise RuntimeError(
                f"YCS Ask {schema.__name__} invocation failed "
                f"({type(error).__name__}): {detail}"
            ) from error

        messages = result.get("messages") if isinstance(result, dict) else None
        if (
            not isinstance(messages, list)
            and isinstance(result, dict)
            and result.get("raw") is not None
        ):
            messages = [result["raw"]]
        if isinstance(messages, list):
            for message in messages:
                if getattr(message, "usage_metadata", None):
                    try:
                        await domains.settings.llm_counter.service.bump_response(
                            message
                        )
                    except Exception as error:
                        logger.warning(
                            "YCS Ask usage accounting failed schema=%s error_type=%s",
                            schema.__name__,
                            type(error).__name__,
                        )
        validation_errors: list[dict[str, Any]] = []
        parsed = _parse_result(
            result,
            schema,
            allowed_evidence_ids=allowed_evidence_ids,
            validation_errors=validation_errors,
        )
        if isinstance(parsed, agents.ask.schemas.EvidenceAnswer):
            available_ids = set(allowed_evidence_ids)
            valid_claims = []
            for claim in parsed.claims:
                claim_ids = list(
                    dict.fromkeys(
                        str(item)
                        for item in claim.evidence_ids
                        if str(item) in available_ids
                    )
                )
                if claim.text.strip() and claim_ids:
                    valid_claims.append(
                        claim.model_copy(update={"evidence_ids": claim_ids})
                    )
            if valid_claims:
                parsed = parsed.model_copy(
                    update={"claims": valid_claims, "abstention_reason": ""}
                )
            elif not parsed.claims and parsed.abstention_reason.strip():
                parsed = parsed.model_copy(
                    update={
                        "claims": [],
                        "abstention_reason": parsed.abstention_reason.strip(),
                    }
                )
            else:
                parsed = None
                validation_errors.append(
                    {
                        "location": ["claims"],
                        "type": "no_supported_claims_or_abstention_reason",
                    }
                )
        if parsed is not None:
            return parsed
        logger.warning(
            "YCS Ask structured response parse failed schema=%s attempt=%d output_shape=%s validation_errors=%s",
            schema.__name__,
            attempt + 1,
            _result_shape_summary(result),
            validation_errors[:12],
        )
        previous_failure = validation_errors[:12] or [
            {"location": [], "type": "no_valid_structured_response"}
        ]

    raise errors.StructuredOutputError(
        f"YCS Ask agent returned no valid {schema.__name__} after "
        f"{agents.ask.params.MAX_ATTEMPTS} attempts"
    )
