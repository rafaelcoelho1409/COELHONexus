"""langfuse domain — pure span-attribute encoders, the export span gate and
OTLP string transforms (no I/O, deterministic)."""

from __future__ import annotations
from . import keys, params, patterns

import base64
import json
from collections.abc import Mapping
from pathlib import PurePosixPath
from typing import Any


# --- Export span gate ----------------------------------------------------------


def has_genai_attrs(attributes: Mapping[str, object]) -> bool:
    """True if any attribute key is a `gen_ai.*` semconv name — LiteLLM /
    rotator LLM-call spans carry these."""
    return any(str(key).startswith("gen_ai.") for key in attributes)


def sensitive_otel_attribute_names(
    attributes: Mapping[str, object],
) -> tuple[str, ...]:
    """Return OTel attribute names that may contain prompt or response text."""
    safe_io = {keys.TRACE_INPUT, keys.TRACE_OUTPUT, keys.OBS_INPUT, keys.OBS_OUTPUT}
    prefixes = (
        "gen_ai.input.",
        "gen_ai.output.",
        "gen_ai.prompt.",
        "gen_ai.completion.",
    )
    sensitive = []
    for key, value in attributes.items():
        name = str(key).lower()
        if name in safe_io:
            try:
                decoded = json.loads(str(value))
            except (TypeError, ValueError):
                sensitive.append(str(key))
                continue
            if sanitize_trace_data(decoded) != decoded:
                sensitive.append(str(key))
            continue
        leaf = name.rsplit(".", 1)[-1].replace("-", "_")
        if name in keys.SENSITIVE_OTEL_KEYS or leaf in keys.SENSITIVE_TRACE_KEYS:
            sensitive.append(str(key))
            continue
        if name.startswith(prefixes):
            sensitive.append(str(key))
    return tuple(sensitive)


def has_sensitive_otel_payload(attributes: Mapping[str, object]) -> bool:
    """Return whether OTel attributes contain prompt, response, or exception text."""
    return bool(sensitive_otel_attribute_names(attributes))


def should_export_span(span: Any) -> bool:
    """Reject sensitive OTel spans before they reach Langfuse's HTTP exporter."""
    attributes = dict(getattr(span, "attributes", None) or {})
    if has_sensitive_otel_payload(attributes):
        return False
    status = getattr(span, "status", None)
    if getattr(status, "description", None):
        return False
    for event in getattr(span, "events", None) or ():
        if str(getattr(event, "name", "")).lower() == "exception":
            return False
        event_attributes = dict(getattr(event, "attributes", None) or {})
        if has_sensitive_otel_payload(event_attributes):
            return False
    return True


def sanitize_trace_data(value: Any, *, key: str | None = None) -> Any:
    """Keep safe trace metadata while redacting content-bearing and unknown text."""
    normalized = key.lower().replace("-", "_") if isinstance(key, str) else None
    if normalized in keys.SENSITIVE_TRACE_KEYS:
        return "[redacted]"
    if isinstance(value, Mapping):
        return {
            str(child_key): sanitize_trace_data(child, key=str(child_key))
            for child_key, child in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [sanitize_trace_data(child, key=key) for child in value]
    if isinstance(value, str):
        return value if normalized in keys.SAFE_TRACE_STRING_KEYS else "[redacted]"
    if value is None or type(value) in (int, float, bool):
        return value
    if hasattr(value, "model_dump"):
        try:
            return sanitize_trace_data(value.model_dump(mode="json"), key=key)
        except Exception:
            return "[redacted]"
    return "[redacted]"


def safe_annotation_text(value: str, *, cap: int) -> str:
    """Allow short categorical annotations, not arbitrary user-facing prose."""
    normalized = value.strip()
    if not normalized or any(character.isspace() for character in normalized):
        return "[redacted]"
    if not all(
        character.isascii() and (character.isalnum() or character in "._:=,-")
        for character in normalized
    ):
        return "[redacted]"
    return truncate(normalized, cap)


def is_fastmcp_server_component(attributes: Mapping[str, object]) -> bool:
    """Identify named FastMCP server tool and prompt spans for this app."""
    if attributes.get(keys.FASTMCP_SERVER_NAME) != keys.FASTMCP_NEXUS_SERVER:
        return False
    method = attributes.get(keys.MCP_METHOD_NAME)
    component_type = attributes.get(keys.FASTMCP_COMPONENT_TYPE)
    is_tool = method == "tools/call" and component_type == "tool"
    is_prompt = method == "prompts/get" and component_type == "prompt"
    if not (is_tool or is_prompt):
        return False
    component_key = attributes.get(keys.FASTMCP_COMPONENT_KEY)
    return (
        isinstance(component_key, str)
        and len(component_key) <= 80
        and component_key.startswith(f"{component_type}:")
        and all(
            character.isascii()
            and (character.isalnum() or character in "._:@,-")
            for character in component_key
        )
    )


def is_mcp_transport_drop(
    name: str,
    attributes: Mapping[str, object],
) -> bool:
    """Identify client and transport spans denied before general allow rules.

    Only FastMCP server-side tool and prompt spans bypass the generic
    `tools/call` and `prompts/get` denies; client and transport spans remain
    dropped.
    """
    if is_fastmcp_server_component(attributes) and name.startswith(
        ("tools/call", "prompts/get")
    ):
        return False
    return any(name.startswith(prefix) for prefix in keys.MCP_TRANSPORT_DROPS)


def is_curated_keep(name: str, attributes: Mapping[str, object]) -> bool:
    """Keep explicit domain spans, verified FastMCP components, and task roots.

    No `"rotator."` prefix here (removed 2026-09-22) — that matched spans
    the OLD internal `domains/llm/` gateway used to emit before it was
    retired 2026-09-21 in favor of the external rotator repo +
    `domains/settings/chat`+`embeddings`. Nothing in this app creates a
    `rotator.*`-named span anymore; the external Rotator's own spans (once
    it stops no-op-stubbing them) go through its own exporter pipeline in
    its own process, never through this gate."""
    if attributes.get(keys.KEEP) is True:
        return True
    return (
        is_fastmcp_server_component(attributes)
        or name.startswith(("coelhonexus.bd.", "coelhonexus.ycs.", "mcp.tool."))
        or any(name.startswith(prefix) for prefix in keys.CELERY_DOMAIN_PREFIXES)
    )


def should_keep_span(name: str, attributes: Mapping[str, object]) -> bool:
    """Default-deny allow-list for the LangFuse export arm.

    Only spans explicitly in an allow category reach LangFuse. Everything
    else (HTTP instrumentation, Valkey chatter, Celery internals, health
    probes, unknown spans) is dropped at the processor and exporter — see
    service.py:LangFuseFilterProcessor / LangFuseFilterExporter.
    """
    if is_mcp_transport_drop(name, attributes):
        return False
    if has_sensitive_otel_payload(attributes):
        return False
    return is_curated_keep(name, attributes) or has_genai_attrs(attributes)


# --- OTLP string transforms ----------------------------------------------------


def basic_auth_header(public_key: str, secret_key: str) -> str:
    """HTTP Basic auth value for LangFuse's OTLP endpoint."""
    return base64.b64encode(f"{public_key}:{secret_key}".encode()).decode()


def host_from_otlp_endpoint(endpoint: str) -> str:
    """The LangFuse base URL behind an OTLP endpoint: `endpoint` without its `/api/public/otel*` path."""
    return patterns.OTLP_PATH_RE.sub("", endpoint.rstrip("/"))


def normalize_traces_endpoint(endpoint: str) -> str:
    """Ensure `endpoint` ends with `/v1/traces` (LangFuse's OTLP traces path)."""
    stripped = endpoint.rstrip("/")
    if stripped.endswith("/v1/traces"):
        return stripped
    return f"{stripped}/v1/traces"


# --- Span-attribute encoders ---------------------------------------------------


def truncate(text: str, cap: int) -> str:
    if cap <= 0 or len(text) <= cap:
        return text
    return text[:cap] + f"…+{len(text) - cap}b"


def json_attr(value: Any) -> str:
    try:
        raw = json.dumps(value, ensure_ascii=False, default=str, separators=(",", ":"))
    except Exception:
        raw = json.dumps(str(value), ensure_ascii=False)
    return truncate(raw, params.JSON_ATTR_CAP)


def metadata_key(key: str) -> str:
    safe = patterns.SAFE_KEY_RE.sub("_", str(key).strip())
    return safe.strip("._-") or "value"


def metadata_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return truncate(value, params.METADATA_VALUE_CAP)
    if isinstance(value, (int, float, bool)):
        return str(value)
    try:
        raw = json.dumps(value, ensure_ascii=False, default=str, separators=(",", ":"))
    except Exception:
        raw = str(value)
    return truncate(raw, params.METADATA_VALUE_CAP)


def is_not_found(error: Exception) -> bool:
    """Return whether a Langfuse API error represents a missing resource."""
    status_code = getattr(error, "status_code", None)
    if status_code is None:
        status_code = getattr(getattr(error, "response", None), "status_code", None)
    return status_code == 404


def normalize_skill_files(result: Any) -> tuple[dict[str, str], int]:
    """Validate and normalize files returned by the Langfuse skills API."""
    version = getattr(result, "version", None)
    files: dict[str, str] = {}
    for item in getattr(result, "files", ()) or ():
        path = getattr(item, "path", None)
        content = getattr(item, "content", None)
        if not isinstance(path, str) or not isinstance(content, str):
            continue
        relative = PurePosixPath(path)
        if relative.is_absolute() or any(
            part in {"", ".", ".."} for part in relative.parts
        ):
            continue
        files[relative.as_posix()] = content
    if "SKILL.md" not in files or type(version) is not int:
        raise ValueError(
            "Langfuse skill version is missing SKILL.md or a numeric version"
        )
    return files, version
