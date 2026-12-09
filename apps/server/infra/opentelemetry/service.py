"""OTel SDK bootstrap, exporters, and cross-cutting runtime helpers — the
Imperative Shell for this package. Pure decision logic (the baggage-key allow
check, string transforms) lives in `domain.py`; everything here has a side
effect: building resources/exporters, wiring SDK processors, touching global
SDK state, logging. The env vars are read once in `params.py`. The LangFuse
exporter and its span gate live in `infra.langfuse`; `init_otel` only attaches it.

`init_otel()` is idempotent. Call once from FastAPI lifespan + once from
Celery `worker_process_init` — each forked worker needs its own provider
because the parent's SDK state doesn't survive fork().

Env vars (init no-ops when OTEL_EXPORTER_OTLP_ENDPOINT is unset):

  OTEL_EXPORTER_OTLP_ENDPOINT   → Alloy gRPC (e.g. http://alloy:4317)
  OTEL_SERVICE_NAME             → default `coelhonexus-server`
  OTEL_SERVICE_VERSION          → default `1.0.0`
  OTEL_RESOURCE_ATTRIBUTES      → comma-separated `k=v` extras
"""

from __future__ import annotations
import infra
from . import domain, entities, keys, params

import contextlib
import functools
import inspect
import logging
import time
from collections.abc import Callable, Iterator, Mapping

from opentelemetry import baggage, context, metrics, trace
from opentelemetry.trace import Status, StatusCode
from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import (
    OTLPMetricExporter,
)
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import (
    OTLPSpanExporter as GRPCOTLPSpanExporter,
)
from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
    OTLPSpanExporter as HTTPOTLPSpanExporter,
)
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import SpanProcessor, TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SpanExporter,
    SpanExportResult,
)
from opentelemetry.instrumentation.celery import CeleryInstrumentor
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.logging import LoggingInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.processor.baggage import BaggageSpanProcessor

logger = logging.getLogger(__name__)


_otel_initialized: bool = False
_tracer = None
_meter = None
_tracer_provider = None
_meter_provider = None
_otel_shutdown = False
_instruments: dict = {}


# ---------------------------------------------------------------------------
# OTLP export-failure log-spam dampener. The filter itself
# (entities.DedupeRateLimitFilter) is a stateful entity with a real
# invariant, not orchestration — this just wires the shared instance onto
# the noisy loggers.
# ---------------------------------------------------------------------------


def quiet_otel_export_logs() -> None:
    """Idempotent — same filter instance reused so Celery-fork re-init
    never double-adds."""
    for name in params.OTEL_NOISY_LOGGERS:
        lg = logging.getLogger(name)
        if entities.DEDUPE_LOG_FILTER not in lg.filters:
            lg.addFilter(entities.DEDUPE_LOG_FILTER)


def _enable_trace_log_correlation() -> None:
    """Keep current logger formats and append trace IDs for Loki extraction."""
    seen: set[int] = set()
    for name in ("", "uvicorn.error", "uvicorn.access", "celery"):
        for handler in logging.getLogger(name).handlers:
            if id(handler) in seen:
                continue
            seen.add(id(handler))
            formatter = handler.formatter or logging.Formatter()
            if isinstance(formatter, entities.TraceContextFormatter):
                continue
            configured_format = getattr(
                getattr(formatter, "_style", None), "_fmt", ""
            )
            if "otelTraceID" in configured_format:
                continue
            handler.setFormatter(entities.TraceContextFormatter(formatter))


# ---------------------------------------------------------------------------
# Resource + exporter builders — Alloy (gRPC) and Langfuse (HTTP). Each is
# best-effort: failure logs + returns False so a flaky backend doesn't block
# init.
# ---------------------------------------------------------------------------


def build_resource() -> Resource:
    attrs: dict = {
        "service.name": params.SERVICE_NAME,
        "service.version": params.SERVICE_VERSION,
        "deployment.environment": params.DEPLOYMENT_ENVIRONMENT,
        "service.namespace": params.SERVICE_NAMESPACE,
    }
    if params.GIT_SHA:
        attrs[keys.BUILD_GIT_SHA] = params.GIT_SHA
    if params.HELM_CHART_VERSION:
        attrs[keys.BUILD_HELM_CHART_VERSION] = params.HELM_CHART_VERSION
    if params.RESOURCE_ATTRIBUTES:
        attrs.update(domain.parse_resource_attributes(params.RESOURCE_ATTRIBUTES))
    return Resource.create(attrs)


def _bsp_kwargs() -> dict:
    """Shared BatchSpanProcessor settings (env overrides applied in `params`)."""
    return {
        "max_queue_size": params.BSP_MAX_QUEUE_SIZE,
        "max_export_batch_size": params.BSP_MAX_EXPORT_BATCH_SIZE,
        "schedule_delay_millis": params.BSP_SCHEDULE_DELAY_MS,
        "export_timeout_millis": params.BSP_EXPORT_TIMEOUT_MS,
    }


def add_alloy_exporter(tracer_provider) -> bool:
    """gRPC OTLP → Alloy → LGTM."""
    endpoint = params.OTLP_ENDPOINT
    if not endpoint:
        logger.info("[otel] OTEL_EXPORTER_OTLP_ENDPOINT unset — Alloy export disabled")
        return False
    try:
        exporter = GRPCOTLPSpanExporter(
            endpoint=endpoint,
            insecure=domain.is_insecure_endpoint(endpoint),
            timeout=params.OTLP_TIMEOUT_S,
        )
        tracer_provider.add_span_processor(
            BatchSpanProcessor(exporter, **_bsp_kwargs())
        )
        logger.info(f"[otel] Alloy gRPC OTLP exporter attached → {endpoint}")
        return True
    except Exception as e:
        logger.warning(
            f"[otel] failed to attach Alloy exporter "
            f"({type(e).__name__}: {e}); continuing without it"
        )
        return False


class FilterSpanProcessor(SpanProcessor):
    """Processor-side gate: forwards only spans `keep(name, attributes)` accepts.
    Reduces queue pressure before the authoritative `FilterSpanExporter`."""

    def __init__(
        self,
        inner: SpanProcessor,
        keep: Callable[[str, Mapping], bool],
        span_keep: Callable[[object], bool] | None = None,
    ) -> None:
        self._inner = inner
        self._keep = keep
        self._span_keep = span_keep

    def on_start(self, span, parent_context=None):
        self._inner.on_start(span, parent_context)

    def on_end(self, span) -> None:
        keep_attributes = self._keep(span.name or "", dict(span.attributes or {}))
        keep_span = self._span_keep is None or self._span_keep(span)
        if keep_attributes and keep_span:
            self._inner.on_end(span)

    def shutdown(self) -> None:
        self._inner.shutdown()

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return self._inner.force_flush(timeout_millis)


class FilterSpanExporter(SpanExporter):
    """Last gate before export; spans `keep(name, attributes)` rejects are
    dropped here."""

    def __init__(
        self,
        inner: SpanExporter,
        keep: Callable[[str, Mapping], bool],
        span_keep: Callable[[object], bool] | None = None,
    ) -> None:
        self._inner = inner
        self._keep = keep
        self._span_keep = span_keep

    def export(self, spans) -> SpanExportResult:
        kept = tuple(
            span
            for span in spans
            if self._keep(span.name or "", dict(span.attributes or {}))
            and (self._span_keep is None or self._span_keep(span))
        )
        if not kept:
            return SpanExportResult.SUCCESS
        return self._inner.export(kept)

    def shutdown(self) -> None:
        self._inner.shutdown()

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        inner_flush = getattr(self._inner, "force_flush", None)
        if callable(inner_flush):
            return bool(inner_flush(timeout_millis))
        return True


def add_filtered_http_exporter(
    tracer_provider,
    *,
    endpoint: str,
    headers: dict[str, str],
    timeout_s: int,
    keep: Callable[[str, Mapping], bool],
    span_keep: Callable[[object], bool] | None = None,
) -> None:
    """OTLP/HTTP export of only the spans `keep` accepts, batched with the shared
    BatchSpanProcessor settings. The backend adapter (e.g. `infra.langfuse`)
    owns the endpoint, credentials and the keep policy; this owns the mechanics."""
    raw_exporter = HTTPOTLPSpanExporter(
        endpoint=endpoint, headers=headers, timeout=timeout_s
    )
    tracer_provider.add_span_processor(
        FilterSpanProcessor(
            BatchSpanProcessor(
                FilterSpanExporter(raw_exporter, keep, span_keep), **_bsp_kwargs()
            ),
            keep,
            span_keep,
        )
    )


def add_metric_exporter() -> None:
    """gRPC OTLP metrics → Alloy. LangFuse doesn't ingest metrics."""
    global _meter_provider
    endpoint = params.OTLP_ENDPOINT
    if not endpoint:
        return
    try:
        reader = PeriodicExportingMetricReader(
            OTLPMetricExporter(
                endpoint=endpoint,
                insecure=domain.is_insecure_endpoint(endpoint),
            ),
            export_interval_millis=params.METRIC_EXPORT_INTERVAL_MS,
        )
        provider = MeterProvider(
            resource=build_resource(),
            metric_readers=[reader],
        )
        _meter_provider = provider
        metrics.set_meter_provider(provider)
        logger.info("[otel] metric exporter attached → Alloy gRPC OTLP")
    except Exception as e:
        logger.warning(
            f"[otel] failed to attach metric exporter ({type(e).__name__}: {e})"
        )


# ---------------------------------------------------------------------------
# Baggage propagation — stamp cross-cutting context identifiers into the active OTel
# context so every child span auto-inherits them. No kwargs threading through
# 10 layers.
#
# Pattern:
#     with bag_context(study_id="abc", framework="claude-code"):
#         # every span inside the block carries `study_id` + `framework` attrs
#         await run_pipeline()
#
# `BaggageSpanProcessor` (attached in `init_otel()`) is what mirrors baggage
# entries onto span attributes. Without it baggage still propagates through
# context but won't appear on spans.
# ---------------------------------------------------------------------------


def get_baggage_processor():
    """Return a BaggageSpanProcessor mirroring keys.ALLOWED_BAGGAGE_KEYS
    onto spans.

    Returns None if the optional `opentelemetry-processor-baggage` package
    isn't installed — init_otel() then proceeds without it (baggage still
    propagates in context, just not onto spans)."""
    try:
        return BaggageSpanProcessor(domain.is_allowed_baggage_key)
    except Exception as e:
        logger.warning(f"[otel] BaggageSpanProcessor init failed: {e}")
        return None


@contextlib.contextmanager
def bag_context(**kwargs: str | None) -> Iterator[None]:
    """Attach baggage entries for the duration of the `with` block.

    None values are dropped (lets callers pass optional ids without guards).
    Unknown keys (not in keys.ALLOWED_BAGGAGE_KEYS) still propagate but
    won't be mirrored to spans.
    """
    ctx = context.get_current()
    for key, value in kwargs.items():
        if value is None:
            continue
        baggage_key = keys.BAGGAGE_CONTEXT_KEYS.get(key, key)
        ctx = baggage.set_baggage(baggage_key, str(value), context=ctx)
    token = context.attach(ctx)
    try:
        yield
    finally:
        context.detach(token)


# ---------------------------------------------------------------------------
# Lazy instrument factory — one OTel instrument per MetricSpec in
# entities.INSTRUMENTS. Idempotent: instruments are created on the first
# `get_instrument(key)` call after `init_otel()` has run.
#
# Domain `record_*` functions call `get_instrument(key)` and dispatch on the
# returned instrument's `.add()` (counters) or `.record()` (histograms). A
# None return means OTel isn't initialized (or the registry failed to build)
# — recorders treat it as a no-op.
# ---------------------------------------------------------------------------


def _ensure_instruments() -> dict:
    if _instruments:
        return _instruments
    try:
        meter = get_meter()
        for spec in entities.INSTRUMENTS:
            kwargs = domain.instrument_kwargs(spec.name, spec.description, spec.unit)
            factory = (
                meter.create_counter
                if spec.kind == "counter"
                else meter.create_histogram
            )
            _instruments[spec.key] = factory(**kwargs)
        logger.info(f"[otel-metrics] {len(_instruments)} instruments registered")
    except Exception as e:
        logger.warning(f"[otel-metrics] init failed: {type(e).__name__}: {e}")
    return _instruments


def get_instrument(key: str):
    """Return the OTel instrument for `key`, or None if init failed."""
    return _ensure_instruments().get(key)


def record_workflow_node_run(
    *, workflow: str, stage: str, node: str, outcome: str, duration_s: float
) -> None:
    """Record bounded LangGraph RED metrics while its node span is active."""
    attributes = {
        "coelhonexus.workflow.name": workflow,
        "coelhonexus.workflow.stage": stage,
        "coelhonexus.workflow.node": node,
        "coelhonexus.outcome": outcome,
    }
    try:
        runs = get_instrument("workflow_node_runs")
        duration = get_instrument("workflow_node_duration")
        if runs is not None:
            runs.add(1, attributes)
        if duration is not None:
            duration.record(max(0.0, duration_s), attributes)
    except Exception as error:
        logger.debug(
            "[otel-metrics] workflow node recording skipped: %s",
            type(error).__name__,
        )


def record_bd_workflow_run(
    *, feature: str, outcome: str, duration_s: float
) -> None:
    """Record BD feature RED metrics while the enclosing trace is active."""
    attributes = {
        "coelhonexus.bd.feature": feature,
        "coelhonexus.outcome": outcome,
    }
    try:
        runs = get_instrument("bd_workflow_runs")
        duration = get_instrument("bd_workflow_duration")
        if runs is not None:
            runs.add(1, attributes)
        if duration is not None:
            duration.record(max(0.0, duration_s), attributes)
    except Exception as error:
        logger.debug(
            "[otel-metrics] BD workflow recording skipped: %s",
            type(error).__name__,
        )


# ---------------------------------------------------------------------------
# Bootstrap
# ---------------------------------------------------------------------------


def _instrument_libraries() -> None:
    """Auto-instrument httpx/logging/celery once per process.
    Valkey intentionally excluded: task-queue chatter produces thousands of
    zero-value spans. Celery here covers the PRODUCER side (traceparent
    injection on `.delay()`); workers re-instrument idempotently on consume
    via `init_otel_for_celery_worker`."""
    try:
        HTTPXClientInstrumentor().instrument()
    except Exception as e:
        logger.debug(f"[otel] httpx instrumentation skipped: {e}")
    try:
        LoggingInstrumentor().instrument(
            set_logging_format=True,
            inject_trace_context=True,
        )
        _enable_trace_log_correlation()
    except Exception as e:
        logger.debug(f"[otel] logging instrumentation skipped: {e}")
    try:
        CeleryInstrumentor().instrument()
    except Exception as e:
        logger.debug(f"[otel] celery instrumentation skipped: {e}")


def init_otel(also_instrument_fastapi_app=None) -> bool:
    """Bootstrap SDK with dual export. Idempotent. `also_instrument_fastapi_app`
    is the FastAPI() instance to auto-instrument (passed from lifespan AFTER
    the app is built; Celery workers skip it)."""
    global _otel_initialized, _tracer, _meter, _tracer_provider

    if _otel_initialized:
        if also_instrument_fastapi_app is not None:
            try:
                FastAPIInstrumentor.instrument_app(
                    also_instrument_fastapi_app,
                    excluded_urls=params.FASTAPI_EXCLUDED_URLS,
                )
            except Exception:
                pass
        return True

    try:
        quiet_otel_export_logs()

        resource = build_resource()
        tracer_provider = TracerProvider(resource=resource)
        _tracer_provider = tracer_provider

        if (bsp := get_baggage_processor()) is not None:
            tracer_provider.add_span_processor(bsp)
            logger.info("[otel] BaggageSpanProcessor attached")

        alloy_ok = add_alloy_exporter(tracer_provider)
        langfuse_ok = infra.langfuse.service.add_exporter(tracer_provider)

        trace.set_tracer_provider(tracer_provider)
        _tracer = trace.get_tracer(
            params.INSTRUMENTATION_SCOPE_NAME,
            params.INSTRUMENTATION_SCOPE_VERSION,
        )

        add_metric_exporter()
        _meter = metrics.get_meter(
            params.INSTRUMENTATION_SCOPE_NAME,
            params.INSTRUMENTATION_SCOPE_VERSION,
        )

        _instrument_libraries()

        if also_instrument_fastapi_app is not None:
            try:
                FastAPIInstrumentor.instrument_app(
                    also_instrument_fastapi_app,
                    excluded_urls=params.FASTAPI_EXCLUDED_URLS,
                )
                logger.info("[otel] FastAPI app instrumented")
            except Exception as e:
                logger.warning(f"[otel] FastAPI instrumentation failed: {e}")

        _otel_initialized = True
        exporters = domain.active_exporter_names(
            alloy_ok=alloy_ok, langfuse_ok=langfuse_ok
        )
        logger.info(
            f"[otel] initialized — exporters=[{', '.join(exporters) or 'none'}]"
        )
        return True
    except Exception:
        logger.exception("[otel] init failed")
        return False


def shutdown_otel(timeout_millis: int = 5000) -> None:
    """Flush and stop process-local OTel exporters during graceful shutdown."""
    global _otel_shutdown
    if _otel_shutdown:
        return
    _otel_shutdown = True

    providers = tuple(
        provider
        for provider in (_tracer_provider, _meter_provider)
        if provider is not None
    )
    for provider in providers:
        force_flush = getattr(provider, "force_flush", None)
        if not callable(force_flush):
            continue
        try:
            if not force_flush(timeout_millis=timeout_millis):
                logger.warning("[otel] exporter flush timed out during shutdown")
        except Exception as error:
            logger.warning(
                "[otel] exporter flush failed during shutdown (%s)",
                type(error).__name__,
            )

    try:
        infra.langfuse.service.shutdown()
    except Exception as error:
        logger.warning("[otel] Langfuse SDK shutdown failed (%s)", type(error).__name__)

    for provider in providers:
        try:
            provider.shutdown()
        except Exception as error:
            logger.warning(
                "[otel] provider shutdown failed (%s)", type(error).__name__
            )


def get_tracer():
    """Global tracer (after init_otel). Falls back to a no-op tracer."""
    if _tracer is not None:
        return _tracer
    return trace.get_tracer(params.INSTRUMENTATION_SCOPE_NOOP_NAME)


def get_meter():
    """Global meter (after init_otel). Falls back to a no-op meter."""
    if _meter is not None:
        return _meter
    return metrics.get_meter(params.INSTRUMENTATION_SCOPE_NOOP_NAME)


# ---------------------------------------------------------------------------
# Tracing API for the rest of the code — the only module that imports
# `opentelemetry`, so domains and routers reach spans dotted through here.
# ---------------------------------------------------------------------------

SpanKind = trace.SpanKind
Status = trace.Status
StatusCode = trace.StatusCode
get_current_span = trace.get_current_span
get_current_context = context.get_current


def tag_celery_task(task_id: str) -> None:
    """Stamp the active (request) span with the id of the Celery task it enqueued."""
    trace.get_current_span().set_attribute(keys.CELERY_TASK_ID, task_id)


def current_trace_id() -> str | None:
    """32-hex id of the active trace (all zeros when no span is active), or None
    when it cannot be read."""
    try:
        return format(trace.get_current_span().get_span_context().trace_id, "032x")
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Shared span helpers — one implementation for every client span (`db.*`,
# `aws.s3.*`, ...), the pipeline-node decorator and the attribute setter that
# the domains and the other infra modules used to copy.
# ---------------------------------------------------------------------------


@contextlib.contextmanager
def client_span(
    name: str,
    attributes: Mapping[str, object] | None = None,
    *,
    kind=None,
) -> Iterator[object | None]:
    """Span `name` (CLIENT kind unless `kind` says otherwise) around a call to an
    external system. None-valued attributes are dropped. On an exception the span
    gets `error.type` + the recorded exception, and the exception propagates."""
    tracer = get_tracer()
    if tracer is None:
        yield None
        return
    with tracer.start_as_current_span(
        name,
        kind=kind if kind is not None else trace.SpanKind.CLIENT,
        attributes={k: v for k, v in (attributes or {}).items() if v is not None},
        record_exception=False,
        set_status_on_exception=False,
    ) as span:
        try:
            yield span
        except Exception as e:
            span.set_attribute("error.type", type(e).__name__)
            span.set_status(Status(StatusCode.ERROR))
            raise


def db_span(system: str, operation: str, **attrs) -> contextlib.AbstractContextManager:
    """Database client span using current OTel database semantic conventions."""
    return client_span(
        f"db.{system}.{operation}",
        {"db.system.name": system, "db.operation.name": operation, **attrs},
    )


def attach_span_attrs(prefix: str, attrs: Mapping[str, object]) -> None:
    """Set `<prefix>.<key>` attributes on the current span; no-op without a recording
    span; None values skipped; never raises."""
    try:
        span = trace.get_current_span()
        if hasattr(span, "is_recording") and not span.is_recording():
            return
        for k, v in attrs.items():
            if v is None:
                continue
            span.set_attribute(f"{prefix}.{k}", v)
    except Exception:
        pass


def node_tracer(
    *,
    prefix: str,
    workflow: str,
    stage: str,
    span_prefix: str,
    state_attrs: Callable[[dict], Mapping[str, object]],
    context: Callable[[dict, str], contextlib.AbstractContextManager] | None = None,
) -> Callable[[str], Callable]:
    """Build the `traced(name)` decorator for one pipeline's LangGraph nodes.

    Each call of a decorated node becomes a top-level span `<span_prefix>.<name>`
    (workflow-node kind, kept by the LangFuse gate) carrying `<prefix>.node`, the
    attributes `state_attrs(state)` returns (each prefixed `<prefix>.`), and
    `<prefix>.ok` / `.error_type` on completion. `prefix` is the
    full `coelhonexus.<product>.<feature>` namespace. `context`, when
    given, is a context-manager factory `(state, node_name)` entered around the whole
    call, spans or not, so model usage remains attributable."""

    def traced(name: str) -> Callable:
        def decorator(fn: Callable) -> Callable:
            @contextlib.contextmanager
            def traced_span(state: dict):
                tracer = get_tracer()
                if tracer is None:
                    yield None
                    return

                attrs = {
                    infra.langfuse.keys.KEEP: True,
                    infra.langfuse.keys.KIND: "workflow_node",
                    f"{prefix}.node": name,
                    **{f"{prefix}.{k}": v for k, v in state_attrs(state).items()},
                    infra.langfuse.keys.OBS_META_WORKFLOW: workflow,
                    infra.langfuse.keys.OBS_META_NODE_NAME: name,
                    infra.langfuse.keys.OBS_META_STAGE: stage,
                }
                with tracer.start_as_current_span(
                    f"{span_prefix}.{name}",
                    attributes=attrs,
                    record_exception=False,
                    set_status_on_exception=False,
                ) as span:
                    started_at = time.perf_counter()
                    outcome = "ok"
                    try:
                        yield span
                    except BaseException as error:
                        outcome = "error"
                        span.set_attribute(f"{prefix}.ok", False)
                        span.set_attribute(f"{prefix}.error_type", type(error).__name__)
                        span.set_status(Status(StatusCode.ERROR))
                        raise
                    finally:
                        record_workflow_node_run(
                            workflow=workflow,
                            stage=stage,
                            node=name,
                            outcome=outcome,
                            duration_s=time.perf_counter() - started_at,
                        )

            if inspect.iscoroutinefunction(fn):

                @functools.wraps(fn)
                async def async_wrapper(state: dict, *args, **kwargs):
                    with (
                        context(state, name)
                        if context is not None
                        else contextlib.nullcontext()
                    ):
                        with traced_span(state) as span:
                            result = await fn(state, *args, **kwargs)
                            if span is not None:
                                span.set_attribute(f"{prefix}.ok", True)
                            return result

                return async_wrapper

            @functools.wraps(fn)
            def sync_wrapper(state: dict, *args, **kwargs):
                with (
                    context(state, name)
                    if context is not None
                    else contextlib.nullcontext()
                ):
                    with traced_span(state) as span:
                        result = fn(state, *args, **kwargs)
                        if span is not None:
                            span.set_attribute(f"{prefix}.ok", True)
                        return result

            return sync_wrapper

        return decorator

    return traced


def init_otel_for_celery_worker() -> bool:
    """Celery `worker_process_init` handler. Init OTel + auto-instrument
    Celery tasks (study_id correlation in trace context)."""
    ok = init_otel(also_instrument_fastapi_app=None)
    try:
        CeleryInstrumentor().instrument()
        logger.info("[otel] Celery instrumentation attached (worker)")
    except Exception as e:
        logger.debug(f"[otel] Celery instrumentation skipped: {e}")
    return ok
