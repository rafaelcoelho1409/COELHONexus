"""Inspect one Langfuse trace with bounded, redacted output.

This is an operator CLI, not an API or MCP tool. It requires the server's
Langfuse credentials and accepts one explicit trace ID per invocation.
"""

from __future__ import annotations

import infra

import argparse
import json
import re
import sys
from collections.abc import Mapping
from datetime import datetime
from typing import Any


TRACE_ID_RE = re.compile(r"^[0-9a-fA-F]{32}$")
DEFAULT_LIMIT = 50
MAX_LIMIT = 100


def _value(item: Any, name: str, default: Any = None) -> Any:
    if isinstance(item, Mapping):
        return item.get(name, default)
    return getattr(item, name, default)


def _iso_datetime(value: Any) -> str | None:
    if isinstance(value, datetime):
        return value.isoformat()
    return value if isinstance(value, str) else None


def _safe_observation(observation: Any) -> dict[str, Any]:
    metadata = _value(observation, "metadata")
    return {
        "id": _value(observation, "id"),
        "name": infra.langfuse.domain.safe_annotation_text(
            str(_value(observation, "name", "")),
            cap=160,
        ),
        "type": infra.langfuse.domain.safe_annotation_text(
            str(_value(observation, "type", "")),
            cap=40,
        ),
        "level": _value(observation, "level"),
        "status": infra.langfuse.domain.sanitize_trace_data(
            _value(observation, "status"),
            key="status",
        ),
        "start_time": _iso_datetime(_value(observation, "start_time")),
        "end_time": _iso_datetime(_value(observation, "end_time")),
        "model": infra.langfuse.domain.sanitize_trace_data(
            _value(observation, "model"),
            key="model",
        ),
        "input": infra.langfuse.domain.sanitize_trace_data(
            _value(observation, "input")
        ),
        "output": infra.langfuse.domain.sanitize_trace_data(
            _value(observation, "output")
        ),
        "metadata": infra.langfuse.domain.sanitize_trace_data(metadata),
    }


def inspect_trace(trace_id: str, *, limit: int = DEFAULT_LIMIT) -> dict[str, Any]:
    """Read one trace and return only bounded, metadata-safe observations."""
    client = infra.langfuse.service.get_client()
    if client is None:
        raise RuntimeError("Langfuse client is unavailable")
    page = client.api.observations.get_many(
        trace_id=trace_id,
        limit=limit,
    )
    observations = _value(page, "data", ()) or ()
    return {
        "trace_id": trace_id,
        "observation_count": len(observations),
        "observations": [_safe_observation(item) for item in observations],
    }


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Inspect one Langfuse trace with sensitive content redacted."
    )
    parser.add_argument("--trace-id", required=True)
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT)
    arguments = parser.parse_args()
    if not TRACE_ID_RE.fullmatch(arguments.trace_id):
        parser.error("--trace-id must be a 32-character hexadecimal trace ID")
    arguments.trace_id = arguments.trace_id.lower()
    if not 1 <= arguments.limit <= MAX_LIMIT:
        parser.error(f"--limit must be between 1 and {MAX_LIMIT}")
    return arguments


def main() -> int:
    arguments = _arguments()
    try:
        result = inspect_trace(arguments.trace_id, limit=arguments.limit)
    except Exception as error:
        print(
            f"Langfuse trace lookup failed ({type(error).__name__})",
            file=sys.stderr,
        )
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
