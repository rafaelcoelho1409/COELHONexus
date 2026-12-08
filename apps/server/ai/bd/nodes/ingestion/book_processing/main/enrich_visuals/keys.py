"""Recognized visual payload and response wrapper keys."""

VISUAL_PAYLOAD_FIELDS = frozenset(
    {
        "decision",
        "kind",
        "confidence",
        "rationale",
        "diagram_nodes",
        "diagram_edges",
        "table_headers",
        "table_rows",
        "chart_rows",
        "map_features",
        "equation_latex",
        "code_text",
        "transcribed_text",
        "timeline_events",
    }
)
VISUAL_RESPONSE_WRAPPER_KEYS = (
    "structured_response",
    "output",
    "result",
    "data",
    "args",
    "arguments",
    "function",
    "function_call",
    "tool_calls",
    "parsed",
    "json",
    "text",
)
