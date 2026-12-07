# YCS Langfuse observability

YCS uses the shared Langfuse infrastructure adapter for traces, prompt and
skill versions, and evaluation scores. The existing Valkey LLM counter remains
the source for live per-run and per-node usage in the UI; Langfuse adds trace
and aggregate analysis.

## Runtime signals

- Ask, Query, ingestion graph extraction, and their LangChain calls use the
  existing OTel workflow traces plus Langfuse callbacks where they add agent
  structure.
- Query emits `ycs.query.valid` and `ycs.query.repair_attempted` scores. Ask
  feedback continues to use the existing human-score route.
- Prompt and skill versions loaded during a workflow are attached to its trace;
  generation metadata includes the active prompt and skill versions.
- Langfuse callback inputs and outputs are masked. YCS Ask trace I/O stores
  route, mode, status, lengths, and quality counts, without question or answer
  text. Model and token usage remain available.
- FastMCP propagates the application trace context while the application keeps
  ownership of its curated workflow spans.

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

The Query safety skill is published as `ycs-query-safety`. System prompt names
are namespaced as `ycs.*`; Ask RAG prompts use names such as
`ycs.ask.rag.generate` and `ycs.ask.rag.hallucination`.
