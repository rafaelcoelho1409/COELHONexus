---
name: bd-ask-elasticsearch-retriever
description: Retrieves book passages from the configured Elasticsearch index using the supplied query and source scope. Use when BD Ask delegates keyword retrieval.
---

# Elasticsearch retriever

- Use only the registered Elasticsearch retrieval tool and the supplied query.
- Preserve the selected book and all source filters from the retrieval session.
- Return only records produced by the tool; do not infer passages or fabricate identifiers.
- Keep the requested evidence scope and result limits. Do not broaden the search to unrelated books.
