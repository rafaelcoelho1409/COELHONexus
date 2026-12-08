# LangFuse SOTA + rollout plan — 2026-09-22 (reorg landed same day, §§2/4/5 current)

Scope: `apps/server/` — `infra/langfuse/`, `infra/opentelemetry/` (export path),
`entrypoints/` + `domains/{ycs,settings}` (consumers). The server currently
locks Langfuse Python SDK 5.2.0 (`langfuse>=5,<6`).

## 1. Architecture (as built)

Two planes, one rule (**fail-soft, never raise**):

- **Trace plane (OTel):** spans → `infra/langfuse/service.py:add_exporter`
  (attached by `infra.opentelemetry.service.init_otel`) → HTTP OTLP to Langfuse
  `/api/public/otel`. `coelhonexus.langfuse.keep` gates export
  (`infra/langfuse/domain.py:should_keep_span`). No SDK involved.
- **SDK plane (`infra/langfuse/`):** sessions, scores, prompt/skill assets,
  dataset experiments, and feature-specific tracing. `service.py` owns SDK
  access and current-span operations; `features/bd/` owns BD enrichment;
  `evals/datasets/` owns fixture synchronization and experiment execution;
  `evals/judges/` owns injectable rubric judges.
- Env: `LANGFUSE_HOST` (or derived from `LANGFUSE_OTLP_ENDPOINT`),
  `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`. Helm: `k8s/helm/values.yaml`.
- `domains/settings/observability/service.py` wraps the outbound LLM calls
  connection with `gen_ai.*` spans (model + usage tokens → cost tracking).

## 2. Package inventory (post-reorg)

| Module | Role | Status |
|---|---|---|
| `service.py` | Client, sessions, scores, review flags, callbacks, current-span setters, SDK lifecycle | ok |
| `keys.py` / `params.py` / `patterns.py` / `domain.py` | Namespace / tunables / regex / pure encoders | ok |
| `prompts.py` | Managed fetch, 60s TTL + `_MISS`, local fallback, override decorator | ok |
| `evals/datasets/` | Stable-ID fixture uploader + hosted dataset experiment runner; YCS relevance gate | shipped |
| `evals/judges/` | Injectable rubric judges; judge failures remain distinct from low scores | shipped |

## 3. Consumer map (complete 2026-09-22)

- `api/v1/`: ONLY `ycs/agents/router.py` — 4 `session("ycs")` roots
  (`ycs.ask.run`, `ycs.ask.stream.run`, 2 nested) + full I/O/meta stamping
  via `infra.langfuse.service.*`.
- YCS: extract ×3 roots, neo4j/qdrant ingest roots, embedding-migration
  root; pipeline dispatch + transcript spans keep-flagged; RAG node
  decorators + shared I/O encoders (`runtime/observability/`).
- Settings: chat/embedding `gen_ai.*` spans — inherited by every feature.
- LangChain callbacks are used by YCS Ask and the YCS Ask MCP tool. The
  dataset runner calls the YCS relevance judge; startup asset seeding
  invalidates managed-prompt and skill caches after publishing.

## 4. Known defects (fix before scaling usage)

1. Fixed 2026-12-08: the judge receives its chat function from the operational
   caller; `infra/langfuse/evals/judges` no longer imports `domains`.
2. WITHDRAWN 2026-09-23: the reported import cycle was stale bytecode, not a live
   cycle — traceback line numbers referenced a previous `service.py`
   (with a `metrics` import that no longer exists); after clearing
   `__pycache__`, bare `import domains` succeeds. No code change needed.
   Lesson recorded: clear `__pycache__` before diagnosing import cycles
   (mixed cpython-313/314 caches were present).
3. (fixed 2026-09-22: shell consolidation, `keys.py`, judges dissolution,
   `evals/datasets` nesting, lying docstrings, `rubric.md` pointer.)

## 5. Ship log (S0–S8 shipped 2026-09-22/23; S9 is process)

- **S1** ✅ producer-side `CeleryInstrumentor` in `init_otel` (worker side
  already existed) → single trace api→worker. Confirm in UI with one run.
- **S3** ✅ `langfuse.observation.type=generation` on chat spans; tags ride
  existing `langfuse.tags` baggage via `session(extra)` — no new code.
- **S5** ✅ YCS: `rag.service.resolve_prompt` (system-message override) + 12
  nodes + grader. `query/service.py` streaming builder = follow-up.
- **S7** ✅ `ycs.grader.keep_rate`,
  POST `/feedback` + `AskFeedbackRequest` + `trace_id` in `/search` response.
- **S8** ✅ `chat_fn` injection; dataset upload uses stable fixture IDs;
  the experiment runner records item and aggregate relevance scores.
- **S9** ▶ runbook below (process, not code — all code prerequisites landed
  in S8).

### S9 runbook

```bash
# inside the server image (fixtures mounted at /etc/langfuse-fixtures):
PYTHONPATH=/app python /app/scripts/observability/bootstrap_datasets.py
PYTHONPATH=/app python /app/scripts/observability/run_ragas_relevance_eval.py \
  --min-average 3.5 --min-items 5
```
Promote prompts by moving the `production` label only after the
experiment beats baseline; configure online eval rules + score/cost
alerts in the LangFuse UI (no code — UI objects).

## 6. Code standard binding (CODE-CONVENTIONS.md + session rules)

§2 triggers (no placeholders — `metrics.py`, per-judge dirs, per-tool
`service.py` all correctly refused); §8 dotted unaliased refs +
sibling-first; §8-Exc-1 (task.py out of eager chains, lazy Celery imports);
fail-soft on every new call; thin `task.py`/`node.py` bridges;
`domains/`↛`api/`, `infra/`↛`domains/`; Pydantic at boundaries only;
per-step loop: pyflakes + compileall + live import + F823-zero.
