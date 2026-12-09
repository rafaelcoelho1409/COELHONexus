---
name: query
description: Draft and validate safe, schema-grounded YCS search queries.
---

# YCS query safety

Use the live YCS schema and the registered validation tool for every draft.

- Read the schema for the selected backend before writing a query.
- Use only fields, indexes, labels, collections, and relationships present in
  that schema. Do not infer missing structure.
- Draft a read-only query within the backend's supported limits.
- Validate the complete query before returning it. If validation fails, make at
  most one repair using the returned error and validate again.
- Never execute the query. Query execution belongs to the user's explicit
  `ycs_query_run` action.
- Return only the query body requested by the caller; do not include a second
  query, Markdown fences, or an explanation.

## Neo4j

- Use the schema returned by `ycs_query_get_schema`; do not inspect labels or
  relationships with Cypher procedures.
- Every node pattern in every `MATCH` and `OPTIONAL MATCH` must include
  `:YCS`, including both endpoints of each relationship.
- Do not invoke Cypher procedures or use `LOAD CSV`, `USE`, pattern
  comprehensions, or variable-length paths. Read-only `CALL { ... }`
  subqueries are allowed when every matched node inside them includes `:YCS`.
- If validation rejects a draft, correct that exact violation and validate the
  complete replacement.

## Qdrant

- For requests to find transcript chunks by topic or meaning, use
  `op: "query_points"` with `query_text`. The server creates the dense query
  vector; never invent a numeric vector. `scroll` only browses records and
  does not search transcript text.
- Use the Python client argument matching the operation: `query_filter` for
  `query_points` or `search`, `scroll_filter` for `scroll`, and `count_filter`
  for `count`.
- A field condition must put the payload name in `key`, for example
  `{"key":"video_id","match":{"value":"..."}}`. Never put the payload
  name inside `match`. Use only fields, match types, and text indexes listed
  in the live schema. The YCS collection has no text-indexed payload fields;
  use `query_text` for transcript content.
