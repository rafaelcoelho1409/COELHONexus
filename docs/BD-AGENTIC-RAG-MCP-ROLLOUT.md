# BD Agentic RAG and FastMCP rollout

## Architecture

`/mcp` remains one shared FastMCP endpoint. The BD component registers three capability groups:

- `bd_search_elasticsearch` for bounded BM25 passage retrieval.
- `bd_search_qdrant` for dense and sparse hybrid retrieval.
- `bd_search_neo4j` for fixed read-only entity and relationship retrieval.
- `bd_search_web` for the Settings-selected external Search MCP provider.

The three internal-store tools use the same current-index pointer and exact run and processed-book revision filters already used by BD Ask. They return evidence IDs, citations, and an explicit per-source status. The graph and MCP tools never accept raw Elasticsearch DSL, Cypher, arbitrary Qdrant filters, or arbitrary URLs.

The same BD component exposes lifecycle operations for the existing Agentic Ingestion and processed-book indexing workflows. The tools are `bd_ingestion_get_run`, `bd_ingestion_get_quality_summary`, `bd_ingestion_start_run`, `bd_ingestion_resume_run`, `bd_ingestion_cancel_run`, `bd_ingestion_replay_from_node`, and the corresponding `bd_rag_index_*` read, start, resume, cancel, and replay operations. Mutations go through domain services and the existing Celery workers; MCP does not create a second execution engine. Ingestion start requires a client idempotency key. Replay accepts only graph node IDs and requires explicit confirmation.

Resource templates expose compact, projected run and quality snapshots at `bd://books/{book_id}/ingestion/...` and `bd://books/{book_id}/rag/...`. The prompts `bd_review_ingestion_run` and `bd_diagnose_rag_index_run` guide read-only investigation and do not execute lifecycle tools. Resource and tool reads omit page text, object keys, and backend collection/index names. Current-index reads validate the publication pointer against the run attempt and processed-book revision.

Distill's book-retrieval subgraph fans out to four Distill-owned DeepAgents, each with only its source's MCP adapter tool. Ask has a separate Ask-owned subgraph for Elasticsearch, Qdrant, and Neo4j; Ask's parent graph handles optional external search. Each workflow owns its agent and prompt packages, and each fuses evidence deterministically with reciprocal rank fusion. A specialist's prose is never treated as evidence. The Search MCP lane is optional because it uses an external provider and may incur cost.

The processed-book indexing workflow launched from BD Ingestion lives under `ai/bd/graphs/ingestion/rag_indexing`. Ask's query-time retrieval lives under `ai/bd/graphs/ask/adaptive/subgraphs/book_retrieval`; Distill's retrieval lives under `ai/bd/graphs/distill/book_distillation/subgraphs/book_retrieval`.

## MCP endpoint

The single FastMCP server registers BD tools, resources, and prompts by default on `/mcp`. Agent-side MCP clients call the same server instance in process.

The endpoint has no MCP authentication, per-book allowlist, or read-only mode. All registered BD capabilities, including lifecycle mutations, are available to connected clients.

The Distill web-search tool is registered with the server and resolves the selected Settings Search MCP connection when called. BD Distill invokes it only when the run has external research enabled. A shared Redis limit queues requests above 10 per minute instead of dropping later chapter searches; a missing provider returns an unavailable result.

## Agent rollout

`BD_RAG_SPECIALIST_AGENTS_ENABLED` defaults to `false`. Set it to `true` in a local or internal canary to route BD Ask through the four-specialist graph. The current deterministic Ask retriever remains the default until an evaluation corpus shows improved recall and citation quality at an acceptable latency and model-call cost.

The graph can include Search MCP by passing `include_web=true`; callers must explicitly choose this because web evidence is external and may use a configured provider. BD Ask's existing external-search stage remains in place during the canary.

Distill runs one bounded Search MCP query for each logical chapter. Search snippets are retained as chapter-linked leads, while verified external findings still require the selected provider to expose readable source text and exact supporting quotes. Snippet-only providers can populate the leads but cannot support verified external findings or online-informed visuals. Distill does not use internal book RAG as a substitute for this external research lane.

BD Query's raw database workbench remains separate from the safe evidence tools. Query and other MCP clients can call the shared retrieval tools directly; raw query execution is not exposed through the RAG MCP surface.

## Compatibility and release sequence

The server dependency is on the FastMCP 4 line (`>=4.0.11,<5.0`; lock resolves 4.1.3). The package's seven-day cooldown remains in force, so this feature uses the committed lock and does not move the dependency cutoff. Upgrade FastMCP separately after the cooldown and migration review. DeepAgents and LangGraph upgrades also remain separate dependency changes.

The integration uses FastMCP APIs present in the repository lock; no dependency pin was silently raised as part of this feature. FastMCP Tasks, subscriptions/notifications, and Apps remain deferred. Existing Celery/LangGraph execution remains the owner of long-running ingestion and indexing jobs.

Release in this order:

1. Run offline MCP and partial-backend checks.
2. Validate each source against a sanitized corpus; measure Recall@k, MRR/nDCG, citation precision, p95 latency, and model/tool-call counts.
3. Exercise partial outages, invalid book/run pairs, and Redis quota failures.
4. Expose `/mcp` only to clients intended to receive unrestricted access to the registered capabilities.
5. Enable agentic Ask only after the evaluation gate passes. Keep hosted demo data synthetic/public and keep Settings web search disabled.
6. Add Distill cross-book evidence only after per-user corpus authorization and citation validation are implemented.
