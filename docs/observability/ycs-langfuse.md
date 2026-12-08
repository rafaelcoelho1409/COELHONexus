# YCS Langfuse observability

YCS uses the shared Langfuse infrastructure adapter for traces, prompt and
skill versions, and evaluation scores. The existing Valkey LLM counter remains
the source for live per-run and per-node usage in the UI; Langfuse adds trace
and aggregate analysis.

## Runtime signals

- Ask traces are named `coelhonexus.ycs.ask.run`,
  `coelhonexus.ycs.ask.stream.run`, and `coelhonexus.ycs.ask.mcp`. Query traces
  use `coelhonexus.ycs.query.<backend>.<operation>`; ingestion traces use the
  registered `coelhonexus.ycs.ingestion.*` task name. LangChain callbacks add
  agent structure to these workflows.
- Query emits `coelhonexus.ycs.query.score.valid` and
  `coelhonexus.ycs.query.score.repair_attempted` scores. Ask feedback is
  recorded as `coelhonexus.shared.user.score.feedback`.
- Prompt and skill versions loaded during a workflow are attached to its trace;
  generation metadata includes the active prompt and skill versions.
- Langfuse callback inputs and outputs are masked. YCS Ask trace I/O stores
  route, mode, status, lengths, and quality counts, without question or answer
  text. Model and token usage remain available.
- FastMCP propagates the application trace context while the application keeps
  ownership of its curated workflow spans.
- Langfuse exports reject spans with unsanitized input/output attributes,
  exception text, or status descriptions. The API process and Celery workers
  flush both OpenTelemetry providers and the buffered Langfuse SDK client at
  graceful shutdown.

## Relevance evaluation gate

The checked-in YCS Ask fixtures are uploaded idempotently as
`coelhonexus.ycs.ask.dataset.qa_pairs.v1`. Run the scripts in the server
container after adding or changing fixtures:

```bash
PYTHONPATH=/app python /app/scripts/observability/bootstrap_datasets.py
PYTHONPATH=/app python /app/scripts/observability/run_ragas_relevance_eval.py \
  --min-average 3.5 --min-items 5
```

The evaluation runs the live YCS Ask fast path and records
`coelhonexus.ycs.ask.score.relevance` against each dataset item. The command
exits nonzero unless at least five items receive scores and their average is at
least 3.5/5. Adjust those thresholds explicitly for a different release gate.

## Operator trace lookup

Inspect one trace from the server container with an explicit trace ID:

```bash
PYTHONPATH=/app python /app/scripts/observability/inspect_langfuse_trace.py \
  --trace-id 0123456789abcdef0123456789abcdef
```

The CLI caps observations at 100 and redacts input, output, and arbitrary
metadata. Trace lookup stays behind server-container access; it is not exposed
as a public API or FastMCP tool.

## Publish checked-in assets

The checked-in YCS system prompts and Query safety skill are the local source of
truth. The publisher also reads the thirteen existing Ask RAG system templates
from their prompt modules, so none need to be duplicated into a second folder.

```bash
cd apps/server
uv run python ../../scripts/server/publish_ycs_langfuse_assets.py --dry-run
uv run python ../../scripts/server/publish_ycs_langfuse_assets.py --label staging
```

Review staged prompt and skill versions in Langfuse, then promote them to
`production` or publish with `--label production`. Runtime reads the labels in
`LANGFUSE_YCS_PROMPT_LABEL` and `LANGFUSE_YCS_SKILL_LABEL`; both default to
`production`. Fetches are cached briefly and fall back to checked-in files when
Langfuse is unavailable or an asset is missing.

The Query safety skill is published as
`coelhonexus.ycs.query.skill.query_safety`. Prompt and skill names use
`coelhonexus.{bd,ycs}.<feature>.{prompt,skill}.<path>`; YCS Ask prompts use
names such as `coelhonexus.ycs.ask.prompt.query_classifier` and
`coelhonexus.ycs.ask.prompt.contextualizer`.
