"""Schema-aware argument mapping for MCP search and source-read tools."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any


_QUERY_FIELDS = {
    "search_queries", "searchqueries", "queries", "query", "search_query", "searchquery",
    "objective", "q", "question", "search_terms", "searchterms", "search_term", "searchterm",
    "search_text", "searchtext", "search_phrase", "searchphrase", "search_input", "searchinput",
    "search", "keywords", "term", "text",
}
_ARRAY_QUERY_FIELDS = {
    "search_queries", "searchqueries", "queries", "search_terms", "searchterms", "terms",
}
_SESSION_FIELDS = {
    "session_id", "sessionid", "session", "thread_id", "threadid",
    "conversation_id", "conversationid",
}
_LIMIT_FIELDS = {
    "max_results", "maxresults", "limit", "count", "num_results", "numresults", "results",
}
_URL_FIELDS = {
    "url", "source_url", "sourceurl", "link", "uri", "target_url", "targeturl", "page_url", "pageurl",
}
_MAX_CHAR_FIELDS = {
    "max_chars", "maxchars", "max_length", "maxlength", "char_limit", "charlimit",
    "max_content_chars", "maxcontentchars", "limit",
}


def _schema_for(tool: Any) -> dict[str, Any] | None:
    """Read JSON Schema from native MCP tools and common Pydantic/LangChain wrappers."""
    if isinstance(tool, Mapping):
        if isinstance(tool.get("properties"), Mapping):
            return dict(tool)
        for key in ("inputSchema", "input_schema", "parameters", "args_schema"):
            schema = tool.get(key)
            if isinstance(schema, Mapping) and isinstance(schema.get("properties"), Mapping):
                return dict(schema)

    for attribute in ("inputSchema", "input_schema", "parameters", "args_schema"):
        schema = getattr(tool, attribute, None)
        if isinstance(schema, Mapping) and isinstance(schema.get("properties"), Mapping):
            return dict(schema)
        if schema is None:
            continue
        for method_name in ("model_json_schema", "schema", "model_dump", "dict"):
            method = getattr(schema, method_name, None)
            if callable(method):
                try:
                    resolved = method(by_alias = True) if method_name in {"model_dump", "dict"} else method()
                except Exception:  # noqa: BLE001 — unsupported schemas fail closed.
                    continue
                if isinstance(resolved, Mapping):
                    if isinstance(resolved.get("properties"), Mapping):
                        return dict(resolved)
                    for key in ("inputSchema", "input_schema", "parameters"):
                        nested = resolved.get(key)
                        if isinstance(nested, Mapping) and isinstance(nested.get("properties"), Mapping):
                            return dict(nested)

    for method_name in ("model_dump", "dict"):
        method = getattr(tool, method_name, None)
        if callable(method):
            try:
                resolved = method(by_alias = True)
            except Exception:  # noqa: BLE001 — unsupported wrappers fail closed.
                continue
            if isinstance(resolved, Mapping):
                for key in ("inputSchema", "input_schema", "parameters"):
                    nested = resolved.get(key)
                    if isinstance(nested, Mapping) and isinstance(nested.get("properties"), Mapping):
                        return dict(nested)
    return None


def _valid_shape(tool: Any) -> tuple[dict[str, Any], dict[str, Any], list[str]] | None:
    schema = _schema_for(tool)
    if not isinstance(schema, dict):
        return None
    properties = schema.get("properties", {})
    required = schema.get("required", [])
    if not isinstance(properties, dict) or not isinstance(required, (list, tuple)):
        return None
    return schema, properties, [field for field in required if isinstance(field, str)]


def _has_type(definition: dict[str, Any], expected: str) -> bool:
    kind = definition.get("type")
    if kind == expected or (isinstance(kind, list) and expected in kind):
        return True
    for key in ("anyOf", "oneOf", "allOf"):
        options = definition.get(key)
        if isinstance(options, list) and any(
            isinstance(option, dict) and _has_type(option, expected)
            for option in options
        ):
            return True
    return False


def schema_field_names(tool: Any) -> tuple[list[str], list[str]]:
    """Return only advertised property/required names for safe mismatch diagnostics."""
    shape = _valid_shape(tool)
    if shape is None:
        return [], []
    _, properties, required = shape
    return sorted(name for name in properties if isinstance(name, str)), sorted(required)


def _bounded_result_limit(definition: dict[str, Any], preferred: int = 4) -> int | str | None:
    """Choose a small result count that respects the MCP schema's declared constraints."""
    enum = definition.get("enum")
    if isinstance(enum, list) and enum:
        for value in enum:
            if type(value) is int and value > 0:
                return min(value, preferred)
            if isinstance(value, str) and value.isdigit() and int(value) > 0:
                return str(min(int(value), preferred))
        return None
    minimum = definition.get("minimum")
    maximum = definition.get("maximum")
    result = preferred
    if isinstance(minimum, (int, float)) and not isinstance(minimum, bool):
        result = max(result, int(minimum))
    if isinstance(maximum, (int, float)) and not isinstance(maximum, bool):
        result = min(result, int(maximum))
    if result <= 0:
        return None
    return str(result) if _has_type(definition, "string") else result


def search_arguments(tool: Any, query: str, session_id: str) -> dict[str, Any] | None:
    """Build an MCP search call from declared argument names and JSON types."""
    shape = _valid_shape(tool)
    if shape is None:
        return None
    _, properties, required = shape
    arguments: dict[str, Any] = {}
    has_query = False
    for name, definition in properties.items():
        if not isinstance(name, str) or not isinstance(definition, dict):
            continue
        lowered = name.casefold()
        if lowered in _QUERY_FIELDS:
            if _has_type(definition, "array"):
                items = definition.get("items")
                if lowered not in _ARRAY_QUERY_FIELDS or (
                    isinstance(items, dict) and not _has_type(items, "string")
                ):
                    continue
                arguments[name] = [query]
                has_query = True
            elif _has_type(definition, "string") or not definition.get("type"):
                arguments[name] = query
                has_query = True
        elif lowered in _SESSION_FIELDS:
            if _has_type(definition, "string") or not definition.get("type"):
                arguments[name] = session_id[:100]
        elif lowered in _LIMIT_FIELDS:
            result_limit = _bounded_result_limit(definition)
            if result_limit is not None:
                arguments[name] = result_limit

    # Honor provider-declared defaults for additional required options. Unknown required
    # fields remain unsupported; guessing search filters can silently skew chapter coverage.
    for name in required:
        definition = properties.get(name)
        if name not in arguments and isinstance(definition, dict) and "default" in definition:
            arguments[name] = definition["default"]

    if not has_query or any(field not in arguments for field in required):
        return None
    return arguments


def source_read_arguments(
    tool: Any,
    source_url: str,
    session_id: str,
    max_chars: int,
) -> dict[str, Any] | None:
    """Build a source-read call using only declared MCP parameters."""
    shape = _valid_shape(tool)
    if shape is None:
        return None
    _, properties, required = shape
    arguments: dict[str, Any] = {}
    has_url = False
    for name, definition in properties.items():
        if not isinstance(name, str) or not isinstance(definition, dict):
            continue
        lowered = name.casefold()
        if lowered in _URL_FIELDS:
            arguments[name] = source_url
            has_url = True
        elif lowered in _MAX_CHAR_FIELDS:
            if _has_type(definition, "integer") or _has_type(definition, "number"):
                arguments[name] = max_chars
            elif _has_type(definition, "string"):
                arguments[name] = str(max_chars)
        elif lowered in _SESSION_FIELDS:
            arguments[name] = session_id[:100]

    if not has_url or any(field not in arguments for field in required):
        return None
    return arguments
