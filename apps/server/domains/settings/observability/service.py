"""Client-side gen_ai.* spans and metric recorders around the chat/embeddings endpoint
adapters — the ONLY connection Nexus makes to an external LLM. Before this, every
outbound call showed up as a generic `httpx` POST span with no model/token/latency data and
no `gen_ai.*` attributes, so it never passed `infra.opentelemetry.domain.should_keep_span`'s
LangFuse allow-list either. Attribute and span names live in `keys.py`; the instruments are
registered in `infra.opentelemetry.entities.INSTRUMENTS` (gen_ai_call_duration,
gen_ai_call_total, gen_ai_usage_tokens).

Usage — attributes known only after the response arrives are set on the yielded span inside
the `with` block:

    with chat_completion_span(model=ENDPOINT.model) as span:
        resp = await client.chat.completions.create(**kwargs)
        if span is not None:
            record_chat_response(span, model=resp.model, usage=resp.usage)
"""

from __future__ import annotations

import infra
from . import keys

from contextlib import contextmanager
from collections.abc import AsyncIterator, Iterator
from contextvars import ContextVar
from typing import Any, Literal


_langfuse_callback_active: ContextVar[bool] = ContextVar(
    "langfuse_callback_active",
    default=False,
)


def _langfuse_asset_label(app: str, asset: str) -> str:
    labels = {
        ("bd", "prompt"): infra.langfuse.params.BD_PROMPT_LABEL,
        ("bd", "skill"): infra.langfuse.params.BD_SKILL_LABEL,
        ("ycs", "prompt"): infra.langfuse.params.YCS_PROMPT_LABEL,
        ("ycs", "skill"): infra.langfuse.params.YCS_SKILL_LABEL,
    }
    try:
        return labels[(app, asset)]
    except KeyError as error:
        raise ValueError(f"Unsupported Langfuse asset scope: {app}/{asset}") from error


def get_langfuse_prompt(
    name: str,
    *,
    app: str,
    variables: dict | None = None,
    fallback: str | None = None,
) -> str | None:
    """Resolve a managed prompt through the infrastructure adapter."""
    return infra.langfuse.prompts.get_prompt(
        name,
        label=_langfuse_asset_label(app, "prompt"),
        variables=variables,
        fallback=fallback,
    )


def get_langfuse_skill_files(
    name: str,
    *,
    app: str,
) -> tuple[dict[str, str], int] | None:
    """Resolve a managed skill through the infrastructure adapter."""
    return infra.langfuse.service.get_skill_files(
        name,
        label=_langfuse_asset_label(app, "skill"),
    )


def build_langfuse_callback():
    """Build the LangChain callback when Langfuse is configured."""
    return infra.langfuse.service.build_langchain_callback()


def langfuse_callback_active() -> bool:
    """Return whether the current invocation already has a Langfuse callback."""
    return _langfuse_callback_active.get()


@contextmanager
def langfuse_callback_scope(
    config: dict[str, Any] | None,
    *,
    app: Literal["bd", "ycs"],
    feature: str,
) -> Iterator[dict[str, Any] | None]:
    """Attach one Langfuse callback to a root LangChain invocation.

    Existing callbacks and config fields are preserved. The context marker lets
    usage callbacks avoid emitting a second generation span for the same call.
    """
    invocation_config = dict(config or {})
    current_callbacks = invocation_config.get("callbacks")
    callbacks = None
    if current_callbacks is None:
        callbacks = []
    elif isinstance(current_callbacks, (list, tuple)):
        callbacks = list(current_callbacks)
    has_langfuse_callback = any(
        type(callback).__name__ == "CallbackHandler"
        and type(callback).__module__.startswith("langfuse.")
        for callback in (callbacks or [])
    )
    if current_callbacks is not None and callbacks is None:
        has_langfuse_callback = (
            type(current_callbacks).__name__ == "CallbackHandler"
            and type(current_callbacks).__module__.startswith("langfuse.")
        )
    callback = (
        None
        if (
            _langfuse_callback_active.get()
            or has_langfuse_callback
            or callbacks is None
        )
        else build_langfuse_callback()
    )
    if callback is not None and callbacks is not None:
        callbacks.append(callback)
    if callbacks is not None and (current_callbacks is not None or callbacks):
        invocation_config["callbacks"] = callbacks

    callback_active = (
        _langfuse_callback_active.get()
        or has_langfuse_callback
        or callback is not None
    )
    if callback_active:
        invocation_config.setdefault("run_name", f"coelhonexus.{app}.{feature}")

    token = _langfuse_callback_active.set(callback_active)
    try:
        yield invocation_config if invocation_config else None
    finally:
        _langfuse_callback_active.reset(token)


async def langfuse_astream(
    runnable: Any,
    input: Any,
    config: dict[str, Any] | None,
    *,
    app: Literal["bd", "ycs"],
    feature: str,
    **kwargs: Any,
) -> AsyncIterator[Any]:
    """Stream one root LangChain invocation with its Langfuse callback scope."""
    with langfuse_callback_scope(
        config,
        app=app,
        feature=feature,
    ) as invocation_config:
        async for item in runnable.astream(
            input,
            config=invocation_config,
            **kwargs,
        ):
            yield item


def langfuse_generation_attributes() -> dict[str, str | int]:
    """Return the active managed asset fields for model observations."""
    return infra.langfuse.service.generation_attributes()


@contextmanager
def langfuse_asset_scope(app: str) -> Iterator[None]:
    """Isolate managed assets and promote their versions to the active trace."""
    with infra.langfuse.service.asset_scope():
        try:
            yield
        finally:
            metadata = infra.langfuse.service.loaded_asset_metadata(app)
            infra.langfuse.service.set_current_span_langfuse_trace_metadata(metadata)


def trace_bd_node(feature: str, stage: str, node_name: str, node):
    """Wrap a BD graph node through the infrastructure tracing adapter."""
    return infra.langfuse.features.bd.trace_node(feature, stage, node_name, node)


# ---------------------------------------------------------------------------
# Spans
# ---------------------------------------------------------------------------


def _chat_span_attrs(
    model: str, temperature: float | None, max_tokens: int | None
) -> dict:
    return {
        keys.GEN_AI_SYSTEM: keys.SYSTEM_NEXUS_CHAT_ENDPOINT,
        keys.GEN_AI_OPERATION_NAME: keys.OP_CHAT,
        keys.GEN_AI_REQUEST_MODEL: model,
        keys.GEN_AI_REQUEST_TEMPERATURE: temperature,
        keys.GEN_AI_REQUEST_MAX_TOKENS: max_tokens,
        infra.langfuse.keys.OBSERVATION_TYPE: infra.langfuse.keys.OBSERVATION_TYPE_GENERATION,
        infra.langfuse.keys.KEEP: True,
        **infra.langfuse.service.generation_attributes(),
    }


def chat_completion_span(
    *,
    model: str,
    temperature: float | None = None,
    max_tokens: int | None = None,
):
    """`gen_ai.chat` client span around one chat call (unset temperature / max_tokens are omitted)."""
    return infra.opentelemetry.service.client_span(
        keys.SPAN_NAME_CHAT,
        _chat_span_attrs(model, temperature, max_tokens),
    )


def record_chat_response(
    span: object | None,
    *,
    model: str,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
) -> None:
    """Enrich an open `chat_completion_span` once the response is known."""
    if span is None:
        return
    span.set_attribute(keys.GEN_AI_RESPONSE_MODEL, model)
    if input_tokens is not None:
        span.set_attribute(keys.GEN_AI_USAGE_INPUT_TOKENS, input_tokens)
    if output_tokens is not None:
        span.set_attribute(keys.GEN_AI_USAGE_OUTPUT_TOKENS, output_tokens)


def start_chat_span(
    *,
    model: str,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> object | None:
    """Split-lifecycle counterpart to `chat_completion_span`, for a
    caller that can't wrap the whole call in one `with` block — e.g. a
    LangChain callback (`on_llm_start`/`on_llm_end`/`on_llm_error` are
    three separate invocations, and under concurrency they can
    interleave with OTHER calls' start/end pairs on the same callback
    instance).

    Deliberately uses `start_span`, not `start_as_current_span`: the
    latter attaches the span to the ambient context and expects the
    SAME `with` block (same coroutine, same await chain) to detach it
    — splitting attach/detach across two independent async callback
    invocations trips OTel's context-detach mismatch check under
    concurrency. `start_span` creates the span without touching the
    ambient context, so the caller is responsible for its own
    correlation (e.g. keying it by LangChain's `run_id`) and must pair
    every call with `end_chat_span`."""
    tracer = infra.opentelemetry.service.get_tracer()
    if tracer is None:
        return None
    attrs = {
        k: v
        for k, v in _chat_span_attrs(model, temperature, max_tokens).items()
        if v is not None
    }
    return tracer.start_span(
        keys.SPAN_NAME_CHAT,
        kind=infra.opentelemetry.service.SpanKind.CLIENT,
        attributes=attrs,
    )


def end_chat_span(span: object | None, *, error: BaseException | None = None) -> None:
    """Close a span opened by `start_chat_span`. `start_as_current_span`
    (used by `chat_completion_span`) sets error status/records the
    exception automatically on `with`-block exit; `start_span` does
    neither, so both are done here explicitly on the error path."""
    if span is None:
        return
    try:
        if error is not None:
            span.set_attribute("error.type", type(error).__name__)
            span.set_status(
                infra.opentelemetry.service.Status(
                    infra.opentelemetry.service.StatusCode.ERROR,
                    type(error).__name__,
                )
            )
        span.end()
    except Exception:
        pass


def embedding_span(*, model: str, input_count: int):
    """`gen_ai.embed` client span around one embeddings call."""
    return infra.opentelemetry.service.client_span(
        keys.SPAN_NAME_EMBED,
        {
            keys.GEN_AI_SYSTEM: keys.SYSTEM_NEXUS_EMBEDDING_ENDPOINT,
            keys.GEN_AI_OPERATION_NAME: keys.OP_EMBEDDING,
            keys.GEN_AI_REQUEST_MODEL: model,
            keys.GEN_AI_REQUEST_INPUT_COUNT: input_count,
            infra.langfuse.keys.OBSERVATION_TYPE: infra.langfuse.keys.OBSERVATION_TYPE_EMBEDDING,
            infra.langfuse.keys.KEEP: True,
        },
    )


def record_embedding_response(
    span: object | None,
    *,
    model: str,
    vector_count: int,
) -> None:
    """Enrich an open `embedding_span` once the response is known."""
    if span is None:
        return
    span.set_attribute(keys.GEN_AI_RESPONSE_MODEL, model)
    span.set_attribute(keys.GEN_AI_RESPONSE_EMBEDDING_VECTORS, vector_count)


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------


def record_gen_ai_call(
    *,
    operation: str,
    model: str,
    outcome: str,
    duration_s: float,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
) -> None:
    """`operation` ∈ {chat, embedding}; `outcome` ∈ {ok, timeout, error}."""
    try:
        labels = {
            "coelhonexus.ai.operation": operation,
            "coelhonexus.ai.model": model,
            "coelhonexus.ai.outcome": outcome,
        }
        if (
            inst := infra.opentelemetry.service.get_instrument("gen_ai_call_duration")
        ) is not None:
            inst.record(duration_s, attributes=labels)
        if (
            inst := infra.opentelemetry.service.get_instrument("gen_ai_call_total")
        ) is not None:
            inst.add(1, attributes=labels)
        if (
            input_tokens is not None
            and (
                inst := infra.opentelemetry.service.get_instrument(
                    "gen_ai_usage_tokens"
                )
            )
            is not None
        ):
            inst.record(
                input_tokens,
                attributes={
                    "coelhonexus.ai.operation": operation,
                    "coelhonexus.ai.model": model,
                    "coelhonexus.ai.token.type": "input",
                },
            )
        if (
            output_tokens is not None
            and (
                inst := infra.opentelemetry.service.get_instrument(
                    "gen_ai_usage_tokens"
                )
            )
            is not None
        ):
            inst.record(
                output_tokens,
                attributes={
                    "coelhonexus.ai.operation": operation,
                    "coelhonexus.ai.model": model,
                    "coelhonexus.ai.token.type": "output",
                },
            )
    except Exception:
        pass
