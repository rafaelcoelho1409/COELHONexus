"""LangFuse I/O shell — every SDK / OTel-mutating entry point, fail-soft.

Owns the imperative side; pure encoders live in `domain.py`, prompt management
in `prompts.py`:

  client     — lazy `Langfuse` singleton (`get_client`, `is_available`)
  sessions   — `session(...)`: stamp session_id + user_id into OTel baggage
               (Book Distiller one run, YCS one Ask conversation)
  assets     — cached skill retrieval, startup publishing, and execution-local
               prompt/skill version metadata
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
from . import domain, keys, params, prompts

import contextlib
import importlib
import inspect
import json
import logging
import threading
import time
from collections.abc import Iterator, Mapping
from contextvars import ContextVar
from typing import Any, Literal

from langfuse import Langfuse
from langfuse.langchain import CallbackHandler
from opentelemetry.sdk.trace import TracerProvider

try:
    from langfuse.api.skills import SkillVersionFileInput
except ImportError:
    SkillVersionFileInput = None

try:
    from langfuse.types import MaskOtelSpansResult, OtelSpanPatch
except Exception:
    MaskOtelSpansResult = None
    OtelSpanPatch = None


logger = logging.getLogger(__name__)

_prompt_reference: ContextVar[dict[str, Any] | None] = ContextVar(
    "langfuse_prompt_reference",
    default=None,
)
_available_skills: ContextVar[dict[str, int | None] | None] = ContextVar(
    "langfuse_available_skills",
    default=None,
)
_loaded_prompts: ContextVar[dict[str, int] | None] = ContextVar(
    "langfuse_loaded_prompts",
    default=None,
)
_loaded_skills: ContextVar[dict[str, int] | None] = ContextVar(
    "langfuse_loaded_skills",
    default=None,
)

_skill_cache: dict[tuple[str, str], tuple[float, object]] = {}
_skill_cache_lock = threading.Lock()
_SKILL_MISS = object()

_asset_sync_lock = threading.Lock()
_asset_sync_complete = False
_pending_skill_labels: dict[tuple[str, str], int] = {}


def set_prompt_reference(reference: Mapping[str, Any] | None) -> None:
    """Set the managed prompt used by the next generation in this task."""
    if not reference:
        _prompt_reference.set(None)
        return
    name = reference.get("name")
    version = reference.get("version")
    if not isinstance(name, str) or not name:
        _prompt_reference.set(None)
        return
    normalized: dict[str, Any] = {"name": name}
    if type(version) is int and version > 0:
        normalized["version"] = version
        loaded = dict(_loaded_prompts.get() or {})
        loaded[name] = version
        _loaded_prompts.set(loaded)
    _prompt_reference.set(normalized)


def set_skill_reference(name: str, version: int | None) -> None:
    """Add or remove a managed skill version from the active generation context."""
    current = dict(_available_skills.get() or {})
    if version is None:
        current.pop(name, None)
    else:
        current[name] = version
    _available_skills.set(current)
    if type(version) is int and version > 0:
        loaded = dict(_loaded_skills.get() or {})
        loaded[name] = version
        _loaded_skills.set(loaded)


def generation_attributes() -> dict[str, str | int]:
    """Return Langfuse OTel fields for active prompt and skill versions."""
    attrs: dict[str, str | int] = {}
    prompt = _prompt_reference.get()
    if prompt:
        attrs[keys.OBSERVATION_PROMPT_NAME] = prompt["name"]
        if type(prompt.get("version")) is int:
            attrs[keys.OBSERVATION_PROMPT_VERSION] = prompt["version"]
    skills = [
        {"name": name, "version": version}
        for name, version in sorted((_available_skills.get() or {}).items())
    ]
    if skills:
        attrs[keys.OBSERVATION_SKILLS_AVAILABLE] = json.dumps(
            skills,
            separators=(",", ":"),
        )
    return attrs


def loaded_asset_metadata(prefix: str) -> dict[str, int]:
    """Return version metadata for managed assets loaded in the current scope."""
    metadata = {
        f"{prefix}.prompt.{name}.version": version
        for name, version in sorted((_loaded_prompts.get() or {}).items())
    }
    metadata.update(
        {
            f"{prefix}.skill.{name}.version": version
            for name, version in sorted((_loaded_skills.get() or {}).items())
        }
    )
    return metadata


@contextlib.contextmanager
def asset_scope() -> Iterator[None]:
    """Isolate prompt and skill references for one workflow invocation."""
    prompt_token = _prompt_reference.set(None)
    skills_token = _available_skills.set({})
    prompts_token = _loaded_prompts.set({})
    loaded_skills_token = _loaded_skills.set({})
    try:
        yield
    finally:
        _prompt_reference.reset(prompt_token)
        _available_skills.reset(skills_token)
        _loaded_prompts.reset(prompts_token)
        _loaded_skills.reset(loaded_skills_token)


def _mask_trace_data(*, data: Any, **_: Any) -> Any:
    """Remove user/source text from Langfuse SDK observations.

    The checked-in demo uses Langfuse for trace structure, model/usage
    attributes, and prompt/skill versions. The application already keeps
    content out of its own OTel spans, so SDK-created LangChain observations
    use the same metadata-only policy here.
    """

    return domain.sanitize_trace_data(data)


def _mask_otel_spans(*, params: Any) -> Any:
    """Drop prompt, response, and exception text from SDK-exported OTel spans."""
    try:
        if MaskOtelSpansResult is None or OtelSpanPatch is None:
            raise ImportError("Langfuse OTel masking types are unavailable")

        patches = {}
        for identifier, span in params.spans.items():
            delete = domain.sensitive_otel_attribute_names(
                dict(span.attributes or {})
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
_client_shutdown = False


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
                bool(host),
                valid_credentials,
            )
            return None
        try:
            # This application already owns the global OTel provider and sends
            # filtered spans through `add_exporter`. Keep the SDK client's
            # callback processor isolated so it cannot export those same
            # generation spans a second time.
            client_options = {
                "public_key": pk,
                "secret_key": sk,
                "base_url": host,
                "timeout": params.SDK_TIMEOUT_S,
                "mask": _mask_trace_data,
                "tracer_provider": TracerProvider(),
            }
            if "mask_otel_spans" in inspect.signature(Langfuse).parameters:
                client_options["mask_otel_spans"] = _mask_otel_spans
            if "should_export_span" in inspect.signature(Langfuse).parameters:
                client_options["should_export_span"] = domain.should_export_span
            _client = Langfuse(
                **client_options,
            )
            logger.info(f"[langfuse] SDK client initialized → {host}")
            return _client
        except Exception as e:
            logger.warning(
                f"[langfuse] SDK client init failed ({type(e).__name__}: {e})"
            )
            return None


def make_evaluation(
    *,
    name: str,
    value: float | None,
    comment: str | None = None,
) -> Any:
    """Build an SDK experiment evaluation without exposing SDK imports to callers."""
    sdk = importlib.import_module("langfuse")
    evaluation_type = getattr(sdk, "Evaluation", None)
    if evaluation_type is None:
        experiment = importlib.import_module("langfuse.experiment")
        evaluation_type = getattr(experiment, "Evaluation")
    kwargs: dict[str, Any] = {"name": name, "value": value}
    if comment is not None:
        kwargs["comment"] = domain.safe_annotation_text(comment, cap=240)
    return evaluation_type(**kwargs)


def shutdown() -> None:
    """Flush buffered SDK events and stop its background workers once."""
    global _client_shutdown
    if _client_shutdown or _client is None:
        return
    _client_shutdown = True
    try:
        shutdown_client = getattr(_client, "shutdown", None)
        if callable(shutdown_client):
            shutdown_client()
            return
        flush_client = getattr(_client, "flush", None)
        if callable(flush_client):
            flush_client()
    except Exception as error:
        logger.warning(
            "[langfuse] SDK shutdown failed (%s)", type(error).__name__
        )


def get_skill_files(
    name: str,
    *,
    label: str = params.BD_SKILL_LABEL,
    ttl_s: int = params.SKILL_CACHE_TTL_S,
) -> tuple[dict[str, str], int] | None:
    """Fetch one labeled skill and its files; return None for local fallback."""
    client = get_client()
    if client is None:
        set_skill_reference(name, None)
        return None

    key = (name, label)
    now = time.monotonic()
    with _skill_cache_lock:
        cached = _skill_cache.get(key)
        result = cached[1] if cached and cached[0] > now else None
    if result is _SKILL_MISS:
        set_skill_reference(name, None)
        return None

    if result is None:
        try:
            result = client.api.skills.get(name, label=label, include_content=True)
        except Exception as error:  # noqa: BLE001 — remote Langfuse access must fail soft.
            logger.debug(
                "[langfuse] skill fetch failed for %s (%s): %s",
                name,
                type(error).__name__,
                error,
            )
            result = _SKILL_MISS
        with _skill_cache_lock:
            _skill_cache[key] = (now + ttl_s, result)

    if result is _SKILL_MISS:
        set_skill_reference(name, None)
        return None

    try:
        files, version = domain.normalize_skill_files(result)
        set_skill_reference(name, version)
        return files, version
    except Exception as error:  # noqa: BLE001 — malformed assets use local files.
        logger.debug(
            "[langfuse] skill response invalid for %s (%s): %s",
            name,
            type(error).__name__,
            error,
        )
        set_skill_reference(name, None)
        return None


def invalidate_skill_cache(name: str | None = None) -> None:
    """Clear cached managed skills after publishing or promoting assets."""
    with _skill_cache_lock:
        if name is None:
            _skill_cache.clear()
        else:
            for key in list(_skill_cache):
                if key[0] == name:
                    del _skill_cache[key]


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

    `feature` is folded into baggage as `coelhonexus.workflow.name` so dashboards can slice
    by feature without needing a separate per-feature span attribute.
    `extra` accepts the context fields study_id, channel_id, digest_id,
    framework, arm_name, and tenant; baggage keys use the
    `coelhonexus.context.*` namespace.

    Stamps BOTH namespaced (`coelhonexus.context.session_id`) and LangFuse-recognized
    (`langfuse.session.id`) attribute names — LangFuse only promotes
    a trace's session field when the dotted form is present, so the
    plain form alone won't group traces in the UI.
    """
    base_kwargs: dict = {
        infra.opentelemetry.keys.CONTEXT_SESSION_ID: session_id,
        infra.opentelemetry.keys.CONTEXT_USER_ID: user_id,
        infra.opentelemetry.keys.WORKFLOW_NAME: feature,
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
#     infra.langfuse.service.record_score(
#         "coelhonexus.shared.grader.score.signal_to_noise", 0.83,
#                                         comment="framework=claude-code")
#
# The score attaches to whichever LangFuse trace the OTel span belongs to —
# the `langfuse_otel` LiteLLM callback already ties OTel trace_id ↔
# LangFuse trace_id, so context-based scoring "just works."
# ---------------------------------------------------------------------------


def record_score(
    name: str,
    value: float | str | bool,
    *,
    comment: str | None = None,
    trace_id: str | None = None,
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
                kwargs["comment"] = domain.safe_annotation_text(comment, cap=240)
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
    score: float | None = 1.0,
) -> None:
    """Tag the active trace as needing review. Set span attributes +
    optionally record the shared review-required score."""
    try:
        span = _current_span()
        if span is not None:
            span.set_attribute(keys.REVIEW_REQUIRED_ATTR, True)
            span.set_attribute(
                keys.REVIEW_REASON_ATTR,
                domain.safe_annotation_text(reason, cap=80),
            )
            span.set_attribute(keys.REVIEW_SEVERITY_ATTR, severity)
    except Exception as e:
        logger.debug(f"[langfuse-annotation] span tag failed: {type(e).__name__}: {e}")
    if score is not None:
        try:
            record_score(
                keys.REVIEW_REQUIRED_SCORE,
                float(score),
                comment=f"{severity}: review_required",
            )
        except Exception as e:
            logger.debug(
                f"[langfuse-annotation] score write failed: {type(e).__name__}: {e}"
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
            encoded = domain.json_attr(domain.sanitize_trace_data(input_data))
            span.set_attribute(keys.OBS_INPUT, encoded)
            span.set_attribute(keys.TRACE_INPUT, encoded)
        if output_data is not None:
            encoded = domain.json_attr(domain.sanitize_trace_data(output_data))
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
                domain.metadata_value(domain.sanitize_trace_data(value, key=key)),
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
                domain.metadata_value(domain.sanitize_trace_data(value, key=key)),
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
#     with infra.langfuse.service.session(
#         "coelhonexus.ycs.ask", session_id=conversation_id, user_id=user_id,
#     ):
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


def _skill_file_input_type():
    if SkillVersionFileInput is None:
        raise RuntimeError("Langfuse SDK does not expose its skills publishing API")
    return SkillVersionFileInput


def _safe_error_message(error: Exception) -> str:
    message = str(error)
    for secret in (params.PUBLIC_KEY, params.SECRET_KEY):
        if secret:
            message = message.replace(secret, "[redacted]")
    return message[:300]


def _skill_exists(client, *, name: str, label: str) -> bool:
    try:
        client.api.skills.get(name, label=label)
    except Exception as error:
        if domain.is_not_found(error):
            return False
        raise RuntimeError(
            f"Could not read Langfuse skill {name}/{label} ({type(error).__name__})"
        ) from error
    return True


def _seed_skills(client, *, label: str, catalog: dict[str, list]) -> int:
    changed = 0
    for name, files in catalog.items():
        pending_version = _pending_skill_labels.get((name, label))
        if pending_version is not None:
            client.api.skills.set_labels(name, pending_version, labels=[label])
            del _pending_skill_labels[(name, label)]
            changed += 1
            continue
        if _skill_exists(client, name=name, label=label):
            continue
        version = client.api.skills.create_version(
            files=files,
            commit_message="Sync from checked-in COELHO Nexus skill",
        )
        _pending_skill_labels[(name, label)] = version.version
        client.api.skills.set_labels(version.name, version.version, labels=[label])
        del _pending_skill_labels[(name, label)]
        changed += 1
    return changed


def seed_missing_assets() -> bool:
    """Create missing checked-in BD/YCS prompt and skill assets."""
    global _asset_sync_complete
    if _asset_sync_complete:
        return True

    with _asset_sync_lock:
        if _asset_sync_complete:
            return True
        try:
            if not is_available():
                logger.info(
                    "[langfuse] Startup asset seeding skipped; configure a host and "
                    "project API keys to publish managed prompts and skills."
                )
                return True

            bd_prompts = importlib.import_module(
                "ai.bd.prompts.service"
            ).local_prompt_catalog()
            ycs_prompts = importlib.import_module(
                "ai.ycs.prompts.service"
            ).local_prompt_catalog()
            file_input_type = _skill_file_input_type()
            bd_skills = importlib.import_module(
                "ai.bd.skills.service"
            ).local_langfuse_catalog(file_input_type)
            ycs_skills = importlib.import_module(
                "ai.ycs.skills.service"
            ).local_langfuse_catalog(file_input_type)
            if not all((bd_prompts, ycs_prompts, bd_skills, ycs_skills)):
                raise ValueError(
                    "A checked-in Langfuse prompt or skill catalog is empty"
                )

            client = get_client()
            if client is None:
                raise RuntimeError("Langfuse SDK client could not be initialized")
            skills_api = getattr(getattr(client, "api", None), "skills", None)
            if not all(
                callable(getattr(skills_api, method, None))
                for method in ("get", "create_version", "set_labels")
            ):
                raise RuntimeError("Langfuse SDK skills API is unavailable")

            counts = {
                "BD prompts": prompts.seed_missing_prompts(
                    client,
                    label=params.BD_PROMPT_LABEL,
                    catalog=bd_prompts,
                    feature="BD",
                ),
                "BD skills": _seed_skills(
                    client, label=params.BD_SKILL_LABEL, catalog=bd_skills
                ),
                "YCS prompts": prompts.seed_missing_prompts(
                    client,
                    label=params.YCS_PROMPT_LABEL,
                    catalog=ycs_prompts,
                    feature="YCS",
                ),
                "YCS skills": _seed_skills(
                    client, label=params.YCS_SKILL_LABEL, catalog=ycs_skills
                ),
            }
            clear_sdk_prompt_cache = getattr(client, "clear_prompt_cache", None)
            if callable(clear_sdk_prompt_cache):
                clear_sdk_prompt_cache()
            prompts.invalidate_cache()
            invalidate_skill_cache()
            _asset_sync_complete = True
            logger.info(
                "[langfuse] Startup asset seeding complete; created missing assets: %s",
                ", ".join(f"{name}={count}" for name, count in counts.items()),
            )
            return True
        except Exception as error:  # noqa: BLE001 — Langfuse must not block app startup.
            logger.warning(
                "[langfuse] Startup asset seeding failed (%s: %s); local prompts "
                "and skills remain active.",
                type(error).__name__,
                _safe_error_message(error),
            )
            return False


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
            endpoint=traces_endpoint,
            headers={
                "Authorization": f"Basic {basic}",
                "x-langfuse-ingestion-version": "4",
            },
            timeout_s=params.OTLP_TIMEOUT_S,
            keep=domain.should_keep_span,
            span_keep=domain.should_export_span,
        )
        logger.info(f"[otel] LangFuse HTTP OTLP exporter attached → {traces_endpoint}")
        return True
    except Exception as e:
        logger.warning(
            f"[otel] failed to attach LangFuse exporter "
            f"({type(e).__name__}: {e}); continuing without it"
        )
        return False
