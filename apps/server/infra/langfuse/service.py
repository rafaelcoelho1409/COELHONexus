"""LangFuse I/O shell — every SDK / OTel-mutating entry point, fail-soft.

Owns the imperative side; pure encoders live in `domain.py`, prompt management
in `prompts.py`:

  client     — lazy `Langfuse` singleton (`get_client`, `is_available`)
  sessions   — `session(...)`: stamp session_id + user_id into OTel baggage
               (Book Distiller one run, YCS one Ask conversation)
  scores     — `record_score(...)` onto the active trace
  annotation — `flag_for_review(...)`: span markers + review score
  span attrs — `set_current_span_langfuse_io / _trace_metadata /
               _observation_metadata`: LangFuse attributes on the active span
  callbacks  — `build_langchain_callback(...)` for LangChain agents
  exporter   — `add_exporter(...)`: OTLP/HTTP trace export behind the span gate
               (called by `infra.opentelemetry.service.init_otel`)

Every entry point fails soft: missing package, network, or credentials
yield a graceful no-op + a debug log line, never an exception.

The only module that imports the `langfuse` library; `params.py` owns the
`LANGFUSE_*` env vars.
"""
from __future__ import annotations
import infra
from . import domain, keys, params

import contextlib
import inspect
import logging
import threading
from typing import Any, Iterator, Literal, Mapping

from langfuse import Langfuse
from langfuse.langchain import CallbackHandler


logger = logging.getLogger(__name__)


_SAFE_TRACE_STRING_KEYS = frozenset(
    {
        "backend",
        "class_name",
        "feature",
        "langfuse.observation.prompt.name",
        "langfuse.observation.skills_available",
        "model",
        "model_name",
        "namespace",
        "operation",
        "role",
        "status",
        "tool_name",
        "type",
    }
)
_SENSITIVE_TRACE_KEYS = frozenset(
    {
        "answer",
        "arguments",
        "completion",
        "completions",
        "content",
        "input",
        "inputs",
        "messages",
        "output",
        "outputs",
        "prompt",
        "prompts",
        "query",
        "question",
        "result",
        "text",
        "tool_input",
        "tool_output",
        "transcript",
    }
)
_SENSITIVE_OTEL_KEYS = frozenset(
    {
        "exception.message",
        "exception.stacktrace",
        "gen_ai.completion",
        "gen_ai.prompt",
        "input.value",
        "llm.input_messages",
        "llm.output_messages",
        "langfuse.observation.input",
        "langfuse.observation.output",
        "langfuse.observation.status_message",
        "langfuse.trace.input",
        "langfuse.trace.output",
        "output.value",
        "status.message",
    }
)


def _mask_trace_data(*, data: Any, **_: Any) -> Any:
    """Remove user/source text from Langfuse SDK observations.

    The checked-in demo uses Langfuse for trace structure, model/usage
    attributes, and prompt/skill versions. The application already keeps
    content out of its own OTel spans, so SDK-created LangChain observations
    use the same metadata-only policy here.
    """

    def mask(value: Any, key: str | None = None) -> Any:
        normalized = key.lower().replace("-", "_") if isinstance(key, str) else None
        if normalized in _SENSITIVE_TRACE_KEYS:
            return "[redacted]"
        if isinstance(value, Mapping):
            return {str(child_key): mask(child, str(child_key)) for child_key, child in value.items()}
        if isinstance(value, (list, tuple)):
            return [mask(child) for child in value]
        if isinstance(value, str):
            return value if normalized in _SAFE_TRACE_STRING_KEYS else "[redacted]"
        if value is None or type(value) in (int, float, bool):
            return value
        if hasattr(value, "model_dump"):
            try:
                return mask(value.model_dump(mode="json"), key)
            except Exception:
                return "[redacted]"
        return "[redacted]"

    return mask(data)


def _mask_otel_spans(*, params: Any) -> Any:
    """Drop prompt, response, and exception text from SDK-exported OTel spans."""
    try:
        from langfuse.types import MaskOtelSpansResult, OtelSpanPatch

        patches = {}
        for identifier, span in params.spans.items():
            delete = tuple(
                name
                for name in span.attributes
                if name in _SENSITIVE_OTEL_KEYS
                or name in {"input", "output", "prompt", "completion"}
                or name.startswith((
                    "gen_ai.input.",
                    "gen_ai.output.",
                    "gen_ai.prompt.",
                    "gen_ai.completion.",
                ))
            )
            if delete:
                patches[identifier] = OtelSpanPatch(delete_attributes=delete)
        return MaskOtelSpansResult(span_patches=patches)
    except Exception as error:  # noqa: BLE001 — malformed SDK batches must not break app traces.
        logger.debug("[langfuse] OTel span masking skipped: %s", type(error).__name__)
        return None


# ---------------------------------------------------------------------------
# Client — lazy singleton, env-driven (`params.HOST` / `PUBLIC_KEY` /
# `SECRET_KEY`).
#
# If `LANGFUSE_HOST` is unset, falls back to deriving it from
# `LANGFUSE_OTLP_ENDPOINT` by stripping `/api/public/otel*` — one env var
# configures both the OTLP exporter and the SDK.
# ---------------------------------------------------------------------------

_client = None
_init_lock = threading.Lock()
_init_attempted = False


def _resolve_host() -> str | None:
    if params.HOST:
        return params.HOST.rstrip("/")
    if params.OTLP_ENDPOINT:
        return domain.host_from_otlp_endpoint(params.OTLP_ENDPOINT)
    return None


def _has_project_credentials() -> bool:
    """Accept both generated Langfuse keys and keys seeded by local IaC."""
    return params.PUBLIC_KEY.startswith(("pk-lf-", "lf_pk_")) and (
        params.SECRET_KEY.startswith(("sk-lf-", "lf_sk_"))
    )


def is_available() -> bool:
    """True iff host + real-looking project keys are present (no SDK import)."""
    return bool(_resolve_host() and _has_project_credentials())


def get_client():
    """Return the singleton LangFuse client, or None if init failed.

    Idempotent: a failed init is remembered (returns None on every subsequent
    call within the process — no retries) so we don't pay the import + auth
    cost on every hot-path call."""
    global _client, _init_attempted
    if _client is not None:
        return _client
    if _init_attempted:
        return None
    with _init_lock:
        if _client is not None or _init_attempted:
            return _client
        _init_attempted = True
        host = _resolve_host()
        pk = params.PUBLIC_KEY
        sk = params.SECRET_KEY
        valid_credentials = _has_project_credentials()
        if not (host and valid_credentials):
            logger.info(
                "[langfuse] SDK init skipped — valid host/project keys required "
                "(host=%s valid_project_keys=%s)",
                bool(host), valid_credentials,
            )
            return None
        try:
            # This application already owns the global OTel provider and sends
            # filtered spans through `add_exporter`. Keep the SDK client's
            # callback processor isolated so it cannot export those same
            # generation spans a second time.
            from opentelemetry.sdk.trace import TracerProvider

            client_options = {
                "public_key": pk,
                "secret_key": sk,
                "base_url": host,
                "mask": _mask_trace_data,
                "tracer_provider": TracerProvider(),
            }
            if "mask_otel_spans" in inspect.signature(Langfuse).parameters:
                client_options["mask_otel_spans"] = _mask_otel_spans
            _client = Langfuse(
                **client_options,
            )
            logger.info(f"[langfuse] SDK client initialized → {host}")
            return _client
        except Exception as e:
            logger.warning(
                f"[langfuse] SDK client init failed "
                f"({type(e).__name__}: {e})"
            )
            return None


# ---------------------------------------------------------------------------
# Sessions — group related traces under one user-visible workflow.
#
# `session(...)` stamps `session_id` and `user_id` into OTel baggage so the
# existing `BaggageSpanProcessor` mirrors them onto every child span.
# LangFuse's OTLP ingester reads these baggage-mirrored attributes and
# groups the traces automatically — no SDK call on the trace path.
# ---------------------------------------------------------------------------

@contextlib.contextmanager
def session(
    feature: str,
    session_id: str,
    *,
    user_id: str | None = None,
    **extra: str | None,
) -> Iterator[None]:
    """Tag every span inside the block with session_id + (optional) user_id.

    `feature` is folded into baggage as `pipeline` so dashboards can slice
    by feature without needing a separate per-feature span attribute.
    `extra` accepts any other ALLOWED_BAGGAGE_KEYS entry (study_id,
    channel_id, digest_id, framework, arm_name, tenant).

    Stamps BOTH plain (`session_id`) and LangFuse-recognized
    (`langfuse.session.id`) attribute names — LangFuse only promotes
    a trace's session field when the dotted form is present, so the
    plain form alone won't group traces in the UI.
    """
    base_kwargs: dict = {
        "session_id":          session_id,
        "user_id":             user_id,
        "pipeline":            feature,
    }
    lf_kwargs: dict = {
        keys.SESSION_ID: session_id,
    }
    if user_id is not None:
        lf_kwargs[keys.USER_ID] = user_id
    base_kwargs.update(extra)
    base_kwargs.update(lf_kwargs)
    with infra.opentelemetry.service.bag_context(**base_kwargs):
        yield


# ---------------------------------------------------------------------------
# Scores — quality signals (grader dims, faithfulness, novelty) on the
# active trace. Fire-and-forget; never consulted for control flow.
#
# Pattern (in a domain metric recorder):
#     import infra
#     infra.langfuse.service.record_score("grader.signal_to_noise", 0.83,
#                                         comment="framework=claude-code")
#
# The score attaches to whichever LangFuse trace the OTel span belongs to —
# the `langfuse_otel` LiteLLM callback already ties OTel trace_id ↔
# LangFuse trace_id, so context-based scoring "just works."
# ---------------------------------------------------------------------------

def record_score(
    name: str,
    value: float | int | str | bool,
    *,
    comment:        str | None = None,
    trace_id:       str | None = None,
    observation_id: str | None = None,
) -> None:
    """Attach a score to the active trace (or to `trace_id` if provided)."""
    if trace_id is None and observation_id is None:
        trace_id = infra.opentelemetry.service.current_trace_id()
        if trace_id == "0" * 32:
            trace_id = None
    client = get_client()
    if client is None:
        return
    try:
        if trace_id is not None or observation_id is not None:
            kwargs: dict = {"name": name, "value": value}
            if comment is not None:
                kwargs["comment"] = comment
            if trace_id is not None:
                kwargs["trace_id"] = trace_id
            if observation_id is not None:
                kwargs["observation_id"] = observation_id
            client.create_score(**kwargs)
        else:
            logger.debug("[langfuse] score dropped — no active OTel trace id")
    except Exception as e:
        logger.debug(
            f"[langfuse] record_score({name!r}={value!r}) failed: "
            f"{type(e).__name__}: {e}"
        )


# ---------------------------------------------------------------------------
# Annotation — human-review flagging. When a node detects a low-confidence
# outcome that warrants review, call
# `flag_for_review("rescued N docs")` inside the node's @traced scope.
# Filter the LangFuse UI by either signal to find traces needing attention.
# ---------------------------------------------------------------------------

Severity = Literal["low", "medium", "high"]


def flag_for_review(
    reason: str,
    *,
    severity: Severity = "low",
    score:    float | None = 1.0,
) -> None:
    """Tag the active trace as needing review. Set span attributes +
    optionally record a `review.required` score."""
    try:
        span = _current_span()
        if span is not None:
            span.set_attribute(keys.REVIEW_REQUIRED_ATTR, True)
            span.set_attribute(keys.REVIEW_REASON_ATTR,   reason[:240])
            span.set_attribute(keys.REVIEW_SEVERITY_ATTR, severity)
    except Exception as e:
        logger.debug(
            f"[langfuse-annotation] span tag failed: "
            f"{type(e).__name__}: {e}"
        )
    if score is not None:
        try:
            record_score(
                keys.REVIEW_REQUIRED_SCORE, float(score),
                comment = f"{severity}: {reason[:200]}",
            )
        except Exception as e:
            logger.debug(
                f"[langfuse-annotation] score write failed: "
                f"{type(e).__name__}: {e}"
            )


# ---------------------------------------------------------------------------
# Span attributes — LangFuse-recognized I/O + filterable metadata on the CURRENT
# active span (typically the workflow-root span for Book Distiller and YCS). Keeps COELHO
# Nexus on a single OpenTelemetry tracing plane while still setting the
# LangFuse-specific attributes needed for rich trace previews, filtering and
# evaluations. All fail-soft: no recording span, or any error, is a no-op.
# ---------------------------------------------------------------------------

def _current_span():
    span = infra.opentelemetry.service.get_current_span()
    if hasattr(span, "is_recording") and not span.is_recording():
        return None
    return span


def set_current_span_langfuse_io(
    *,
    input_data: Any | None = None,
    output_data: Any | None = None,
) -> None:
    """Attach LangFuse-recognized I/O attributes to the active span.

    We stamp BOTH observation-level and trace-level forms on workflow-root
    spans. LangFuse can derive trace previews from the root observation, but
    setting the trace fields directly makes the behavior explicit and stable.
    """
    span = _current_span()
    if span is None:
        return
    try:
        if input_data is not None:
            encoded = domain.json_attr(input_data)
            span.set_attribute(keys.OBS_INPUT, encoded)
            span.set_attribute(keys.TRACE_INPUT, encoded)
        if output_data is not None:
            encoded = domain.json_attr(output_data)
            span.set_attribute(keys.OBS_OUTPUT, encoded)
            span.set_attribute(keys.TRACE_OUTPUT, encoded)
    except Exception:
        pass


def set_current_span_langfuse_trace_metadata(
    metadata: Mapping[str, Any] | None,
) -> None:
    """Promote selected workflow fields to filterable LangFuse trace metadata."""
    if not metadata:
        return
    span = _current_span()
    if span is None:
        return
    try:
        for key, value in metadata.items():
            if value is None:
                continue
            span.set_attribute(
                f"{keys.TRACE_META_PREFIX}{domain.metadata_key(key)}",
                domain.metadata_value(value),
            )
    except Exception:
        pass


def set_current_span_langfuse_observation_metadata(
    metadata: Mapping[str, Any] | None,
) -> None:
    """Promote selected fields to filterable LangFuse observation metadata."""
    if not metadata:
        return
    span = _current_span()
    if span is None:
        return
    try:
        for key, value in metadata.items():
            if value is None:
                continue
            span.set_attribute(
                f"{keys.OBS_META_PREFIX}{domain.metadata_key(key)}",
                domain.metadata_value(value),
            )
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Callbacks — LangChain CallbackHandler with fail-soft defaults.
#
# The SDK's `CallbackHandler` takes no session_id/user_id/tags kwargs
# (that's a v2-era signature — confirmed dead via `inspect.signature`:
# real ctor is `(*, public_key=None, update_trace=False, trace_context=None)`).
# It creates spans via the ambient OTel context instead, so session/user
# grouping comes from the SAME `session(...)` baggage mechanism every other
# span in this codebase already relies on — call this from inside a
# `session(...)` block, not by passing session/user args here.
#
# Usage:
#     import infra
#     with infra.langfuse.service.session("ycs", session_id=conversation_id, user_id=user_id):
#         cb = infra.langfuse.service.build_langchain_callback()
#         callbacks = [c for c in (existing_cb, cb) if c is not None]
#         await agent.ainvoke(..., config={"callbacks": callbacks})
#
# Returns None when LangFuse is unavailable — callers filter Nones out.
# ---------------------------------------------------------------------------

def build_langchain_callback():
    """Build a LangChain CallbackHandler that emits to LangFuse, or None
    when the SDK / credentials aren't available."""
    if not is_available():
        return None
    try:
        if get_client() is None:
            return None
        return CallbackHandler(public_key=params.PUBLIC_KEY)
    except Exception as e:
        logger.warning(
            f"[langfuse] CallbackHandler init failed: {type(e).__name__}: {e}"
        )
        return None


# ---------------------------------------------------------------------------
# Trace export — OTLP/HTTP to LangFuse `/api/public/otel`, behind the span
# gate (`domain.should_keep_span`). This module owns the endpoint, credentials
# and gate policy; the exporter mechanics live in `infra.opentelemetry`.
# ---------------------------------------------------------------------------

def add_exporter(tracer_provider) -> bool:
    """HTTP OTLP → Langfuse /api/public/otel. Skipped silently when
    endpoint OR public/secret keys absent."""
    endpoint = params.OTLP_ENDPOINT
    if not endpoint:
        logger.info(
            "[otel] LANGFUSE_OTLP_ENDPOINT unset — LangFuse export disabled "
            "(LGTM-only mode)"
        )
        return False
    pk = params.PUBLIC_KEY
    sk = params.SECRET_KEY
    if not _has_project_credentials():
        logger.warning(
            "[otel] LANGFUSE_OTLP_ENDPOINT set but valid LANGFUSE_PUBLIC_KEY / "
            "LANGFUSE_SECRET_KEY are missing — skipping LangFuse exporter"
        )
        return False
    try:
        basic = domain.basic_auth_header(pk, sk)
        traces_endpoint = domain.normalize_traces_endpoint(endpoint)
        infra.opentelemetry.service.add_filtered_http_exporter(
            tracer_provider,
            endpoint = traces_endpoint,
            headers  = {
                "Authorization": f"Basic {basic}",
                "x-langfuse-ingestion-version": "4",
            },
            timeout_s = params.OTLP_TIMEOUT_S,
            keep = domain.should_keep_span,
        )
        logger.info(
            f"[otel] LangFuse HTTP OTLP exporter attached → {traces_endpoint}"
        )
        return True
    except Exception as e:
        logger.warning(
            f"[otel] failed to attach LangFuse exporter "
            f"({type(e).__name__}: {e}); continuing without it"
        )
        return False
