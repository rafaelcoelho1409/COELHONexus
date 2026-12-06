---
name: ycs-query-safety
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
