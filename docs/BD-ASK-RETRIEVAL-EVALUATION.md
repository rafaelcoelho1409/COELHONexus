# BD Ask retrieval evaluation

BD Ask now fuses Elasticsearch, Qdrant, and Neo4j within each planned query
facet, combines the facet rankings with RRF, keeps Search MCP results in a
separate lane, and cross-encoder reranks at most ten candidates. Source weights
can be set with `BD_ASK_RRF_WEIGHT_ELASTICSEARCH`, `BD_ASK_RRF_WEIGHT_QDRANT`,
and `BD_ASK_RRF_WEIGHT_NEO4J`; defaults are all `1.0`. `BD_ASK_RRF_K` defaults
to `60`. Invalid or negative environment values fall back to those defaults.
Set `BD_ASK_RERANK_ENABLED=0` to disable FlashRank; reranker errors otherwise
fall back to the first-stage ranking. Each reranker call has a 12-second
timeout and also falls back to the first-stage ranking on timeout.

The defaults are intentionally neutral until they are measured on judged BD
Ask questions. A retrieval result from two correlated stores should not receive
a larger weight just because the stores share passages. Qdrant's dense+sparse
hybrid continues to use its native RRF behavior. The repository's pinned
qdrant-client model currently exposes the RRF `k` field but not weighted
prefetch fusion, so tune dense/sparse weights only after upgrading to a client
model that supports them and evaluating that version against the same held-out
queries.

## Judgment file

Create a JSONL file with one query per row. Evidence IDs must match the IDs in
the captured rankings. Assign relevance grades consistently: `0` irrelevant,
`1` marginal, `2` useful, and `3` directly answers the question. Include the
candidate ranking before reranking and the final ranking so candidate recall
and reranker impact can be compared.

```json
{
  "query_id": "q-001",
  "question": "How does the author define X?",
  "relevance": {"qdrant:chunk-17": 3, "elasticsearch:chunk-22": 1},
  "rankings": {
    "facet_rrf": ["elasticsearch:chunk-22", "qdrant:chunk-17"],
    "final": ["qdrant:chunk-17", "elasticsearch:chunk-22"]
  },
  "latency_ms": {"facet_rrf": 420, "final": 438},
  "citation_quality": {
    "final": {
      "total_citations": 2,
      "valid_citations": 2,
      "supported_citations": 2,
      "answer_grounded": true
    }
  }
}
```

The example is schema-only; replace its IDs and labels with real, independently
judged evidence. Include single-facet and multi-facet questions, questions that
need graph relationships, questions with external search enabled, and cases
where one or more stores fail. Keep a held-out set separate from any set used
to choose weights or candidate limits.

## Run the offline comparison

```bash
python scripts/server/evaluate_bd_retrieval.py path/to/judgments.jsonl
```

The report gives macro Recall, MRR, and graded nDCG at 5, 10, and 20, plus mean
and p95 latency when the input has latency measurements. Optional citation
judgments report citation validity, support precision, and grounded-answer
rate. Use identical queries and judgments for each ranking variant. Compare
source ablations and weight changes on a tuning set, then accept a change only
if held-out relevance improves without unacceptable latency or citation
quality regressions.

The runtime fusion diagnostics are available at
`retrieval_diagnostics.fusion`: source weights, candidate counts, reranker
status/latency, and selected book/web counts. These diagnostics help explain
the ranking, but they do not replace human relevance judgments.
