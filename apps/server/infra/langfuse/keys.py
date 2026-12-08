"""langfuse keys — LangFuse OTel attribute namespace (no behavior).

Single source of truth for every `langfuse.*` / review-marker attribute
name stamped by `spans.py` and `service.py`. Consumed outside `service.py`,
hence its own file (§2 `keys.py` trigger).
"""

from __future__ import annotations


# I/O attributes — stamped at BOTH observation and trace level on
# workflow-root spans (see `service.set_current_span_langfuse_io`).
TRACE_INPUT = "langfuse.trace.input"
TRACE_OUTPUT = "langfuse.trace.output"
OBS_INPUT = "langfuse.observation.input"
OBS_OUTPUT = "langfuse.observation.output"

# Metadata prefixes — selected workflow fields are promoted under these
# so they land top-level and filterable instead of the catch-all bucket.
TRACE_META_PREFIX = "langfuse.trace.metadata."
OBS_META_PREFIX = "langfuse.observation.metadata."

# Session grouping — mirrored into OTel baggage by `service.session`.
# LangFuse only promotes the dotted forms, hence both are stamped.
SESSION_ID = "langfuse.session.id"
USER_ID = "langfuse.user.id"

TAGS = "langfuse.tags"

# Baggage keys the OTel baggage processor may mirror onto spans so LangFuse
# promotes them to top-level session / user / tags on the trace.
BAGGAGE_KEYS: frozenset[str] = frozenset({SESSION_ID, USER_ID, TAGS})

# Domain-code span attributes: curated-export opt-in (read by the span gate,
# `domain.is_curated_keep`), trace name, observation type, and the workflow
# metadata promoted to top-level filters.
KEEP = "coelhonexus.langfuse.keep"
KIND = "coelhonexus.langfuse.kind"
TRACE_NAME = "langfuse.trace.name"
OBS_META_WORKFLOW = OBS_META_PREFIX + "workflow"
OBS_META_NODE_NAME = OBS_META_PREFIX + "node_name"
OBS_META_STAGE = OBS_META_PREFIX + "stage"

# Observation typing — an explicit type always wins over ingest inference, so
# chat spans classify as `generation` (cost + Metrics tab) even when
# conventions shift under us.
OBSERVATION_TYPE = "langfuse.observation.type"
OBSERVATION_TYPE_GENERATION = "generation"
OBSERVATION_TYPE_EMBEDDING = "embedding"
OBSERVATION_PROMPT_NAME = "langfuse.observation.prompt.name"
OBSERVATION_PROMPT_VERSION = "langfuse.observation.prompt.version"
OBSERVATION_SKILLS_AVAILABLE = "langfuse.observation.skills_available"

# Trace masking — fields retained as metadata and fields whose values are
# always removed from SDK-created observations and OTel spans.
SAFE_TRACE_STRING_KEYS = frozenset(
    {
        "app",
        "backend",
        "book_id",
        "class_name",
        "channel_id",
        "channel_ids",
        "feature",
        "force_mode",
        "error_type",
        "kind",
        "mode",
        "node_name",
        OBSERVATION_PROMPT_NAME,
        OBSERVATION_SKILLS_AVAILABLE,
        "model",
        "model_name",
        "namespace",
        "operation",
        "pipeline",
        "release",
        "role",
        "route",
        "run_id",
        "task_id",
        "thread_id",
        "retrieval_sources",
        "status",
        "tool_name",
        "type",
        "workflow",
        "stage",
    }
)
SENSITIVE_TRACE_KEYS = frozenset(
    {
        "answer",
        "args",
        "arguments",
        "completion",
        "completions",
        "content",
        "content_preview",
        "context",
        "citations",
        "documents",
        "error",
        "error_message",
        "generation",
        "input",
        "inputs",
        "latest_sub_answer",
        "message",
        "messages",
        "output",
        "outputs",
        "payload",
        "parameters",
        "prompt",
        "prompts",
        "prompt_template",
        "query",
        "question",
        "reason",
        "response",
        "response_body",
        "response_text",
        "result",
        "request",
        "request_body",
        "raw_input",
        "raw_output",
        "search_query",
        "snippet",
        "source_text",
        "sub_question",
        "text",
        "system_instructions",
        "tool_input",
        "tool_output",
        "tool_args",
        "tool_result",
        "transcript",
        "url",
    }
)
SENSITIVE_OTEL_KEYS = frozenset(
    {
        "db.statement",
        "db.query.text",
        "exception.message",
        "exception.stacktrace",
        "gen_ai.completion",
        "gen_ai.prompt",
        "http.request.body",
        "http.response.body",
        "input.value",
        "llm.input_messages",
        "llm.output_messages",
        "messaging.message.body",
        OBS_INPUT,
        "langfuse.observation.status_message",
        OBS_OUTPUT,
        TRACE_INPUT,
        TRACE_OUTPUT,
        "output.value",
        "rpc.request",
        "rpc.response",
        "status.message",
        "url.full",
    }
)

# Span-gate tables (`domain.should_keep_span`). Celery task root spans for
# these domains become the trace root in LangFuse and give the trace its name.
CELERY_DOMAIN_PREFIXES = (
    "run/domains.bd.",
    "run/domains.ycs.",
)

# FastMCP server component attributes used by the MCP span allow-list.
FASTMCP_SERVER_NAME = "fastmcp.server.name"
FASTMCP_COMPONENT_TYPE = "fastmcp.component.type"
FASTMCP_COMPONENT_KEY = "fastmcp.component.key"
MCP_METHOD_NAME = "mcp.method.name"
FASTMCP_NEXUS_SERVER = "COELHO Nexus"

# MCP client and transport spans; domain.py only exempts verified FastMCP
# server-side tool and prompt components from the matching method-name drops.
MCP_TRANSPORT_DROPS = (
    "POST /mcp",
    "GET /mcp",
    "DELETE /mcp",
    "tools/list",
    "tools/call",
    "prompts/list",
    "prompts/get",
    "resources/list",
    "resources/read",
    "resources/templates/list",
)

# Human-review markers (`service.flag_for_review`).
REVIEW_REQUIRED_ATTR = "coelhonexus.shared.review.required"
REVIEW_REASON_ATTR = "coelhonexus.shared.review.reason"
REVIEW_SEVERITY_ATTR = "coelhonexus.shared.review.severity"
REVIEW_REQUIRED_SCORE = "coelhonexus.shared.review.score.required"
