# Archived Distill Retrieval

This directory preserves the removed indexed-retrieval implementation as a
reference while its useful ideas are evaluated for BD Ask and YCS Ask.

The active BD Distill graph does not import or execute these files. Its only
retrieval source is the bounded Search MCP workflow under `apps/server/ai/bd`.

Archived material includes the Elasticsearch, Qdrant, and Neo4j retrieval
agents and prompts, their graph nodes, and the former chapter-scoped retrieval
node. Treat these files as migration references; adapt them to the destination
feature's current schemas, tools, and code standards before reuse.

Remove this archive after the relevant functionality has been migrated or
confirmed unnecessary in both BD Ask and YCS Ask.
