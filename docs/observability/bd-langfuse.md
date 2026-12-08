# BD Langfuse observability

BD sends filtered OpenTelemetry spans to Langfuse when its endpoint and project
credentials are configured. Valkey and RustFS remain the live and persisted
LLM-usage counter sources. Langfuse provides trace exploration, prompt/skill
versioning, and quality scores; without credentials, checked-in prompts and
skills continue to run locally. The placeholder keys in `.env.example` are
rejected as credentials, so a local demo does not try to connect to Langfuse.

## Runtime signals

- Trace names are `coelhonexus.bd.ask`, `coelhonexus.bd.query`,
  `coelhonexus.bd.extraction`, `coelhonexus.bd.ingestion`, and
  `coelhonexus.bd.distill`. Ask traces share a session per conversation thread;
  background runs use their run ID as the session.
- Ask, Ingestion, RAG indexing, and Distill traces include top-level stage spans.
  Model spans retain token usage and include BD run/node metadata.
- Trace input contains IDs, channel, and input lengths only. Ask text, book text,
  generated answers, queries, and prompt/skill contents are not attached.
- LangChain callback observations redact prompt, tool, and model input/output
  content while retaining observation structure, model names, and token usage.
- Trace metadata records managed prompt and skill versions loaded for each
  run; generation observations also link the active prompt and skills when
  they are resolved during invocation. Local fallback assets are not reported
  as Langfuse-managed versions.
- Deterministic scores include run success; Ask confidence, verification, and
  citation count; Query validity; Ingestion page completion, visual failure,
  content reconciliation, fallback, and patch verification; and Distill page
  coverage, citation integrity, quote support, and evidence/reference support.

## Publish checked-in assets

`apps/server/ai/bd/prompts/**/SYSTEM.md` and `apps/server/ai/bd/skills/**/SKILL.md`
remain the source of truth. The publisher creates or updates Langfuse prompt
versions and publishes versioned skills from those files. Both products use
`coelhonexus.{bd,ycs}.<feature>.{prompt,skill}.<path>`, with names such as
`coelhonexus.bd.ask.skill.answerer` and
`coelhonexus.bd.ingestion.skill.page_auditor`.

```bash
cd apps/server
uv run python ../../scripts/server/publish_bd_langfuse_assets.py --dry-run
uv run python ../../scripts/server/publish_bd_langfuse_assets.py --label staging
```

The publisher defaults to `staging`. Review the versions in Langfuse, then
promote them to `production` in the UI or publish with `--label production`.
Applications read the labels selected by `LANGFUSE_BD_PROMPT_LABEL` and
`LANGFUSE_BD_SKILL_LABEL`; both default to `production`. Runtime fetches are
cached briefly and fall back to the checked-in files on errors or missing
assets.

## Langfuse dashboard setup

Filter traces by `app=bd`, then split by `feature`, `book_id`, and `run_id`.
Useful views are:

- Success rate, errors, latency, and model token usage by feature and release.
- Ask confidence, verified-answer rate, and citation count, with Ask traces
  grouped by conversation session.
- Query-valid rate and repair attempts by backend.
- Ingestion page completion, source-patch verification, structured-output
  fallback, visual-failure, content-reconciliation, and metadata-review scores.
- Distill page coverage, citation integrity, quote support, supported-quote
  rate, and valid-source-reference rate.
- Generation metrics grouped by prompt name/version and skill version when a
  managed asset was used.

Keep scores under `coelhonexus.bd.<feature>.score.<name>` so charts group by
product and feature. Score values are deterministic run outcomes; human review
and any model-as-judge evaluation should be tracked as separate score names.
