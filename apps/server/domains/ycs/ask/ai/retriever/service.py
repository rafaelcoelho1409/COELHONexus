"""YCS Ask source retrieval, multi-source coordination, and fusion.

Imperative Shell (`docs/CODE-CONVENTIONS.md` §4): each class here is an
I/O adapter around one backend, all sharing the same
`retrieve(query, channel_ids)` interface so the retrieval service can fan out
uniformly. Per docs/CODE-CONVENTIONS.md §8's strict-merge policy, source
adapters with the same role live together in this `service.py`; deterministic
ranking and evidence rules live in `domain.py`.
"""

from __future__ import annotations
import domains, infra
from . import domain, params, prompts, schemas

import asyncio
import logging
import time
from typing import Any

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings


logger = logging.getLogger(__name__)


# Elasticsearch — lexical passage retriever
class ElasticsearchRetriever:
    """BM25 search over YCS transcript passages. Same
    `retrieve(query, channel_ids)` interface so the retrieval service can fan out uniformly."""

    def __init__(
        self,
        es_client: infra.elasticsearch.service.AsyncElasticsearch,
        top_k: int = params.ES_DEFAULT_TOP_K,
    ) -> None:
        self.es = es_client
        self.top_k = top_k

    async def retrieve(
        self,
        query: str,
        channel_ids: list[str] | None = None,
        *,
        candidate_limit: int | None = None,
    ) -> list[Document]:
        # are kept separate per deprecated (vs always-wrapped) so the
        # ES query planner gets the simpler form on the common path.
        es_query: dict
        if channel_ids:
            es_query = {
                "bool": {
                    "must": {
                        "multi_match": {
                            "query": query,
                            "fields": ["content"],
                            "type": "best_fields",
                        },
                    },
                    "filter": {"terms": {"channel_id": channel_ids}},
                },
            }
        else:
            es_query = {
                "multi_match": {
                    "query": query,
                    "fields": ["content"],
                    "type": "best_fields",
                },
            }

        search_limit = min(
            params.RRF_MAX_DOCUMENTS,
            max(self.top_k, int(candidate_limit or self.top_k)),
        )
        with infra.elasticsearch.service.operation_span(
            index=infra.elasticsearch.keys.INDEX_YCS_RAG_PASSAGES,
            top_k=search_limit,
            channel_filter_count=len(channel_ids) if channel_ids else 0,
        ):
            results = await self.es.search(
                index=infra.elasticsearch.keys.INDEX_YCS_RAG_PASSAGES,
                query=es_query,
                size=search_limit,
                _source=[
                    "video_id",
                    "transcript_id",
                    "parent_video_id",
                    "lang",
                    "content",
                    "channel_id",
                    "chunk_index",
                    "total_chunks",
                    "source_char_start",
                    "source_char_end",
                    "part_index",
                    "part_total",
                    "chunking_policy_version",
                    "chunk_size_chars",
                    "chunk_overlap_chars",
                    "index_profile_fingerprint",
                ],
            )
        hits = results["hits"]["hits"]
        video_ids = list({h["_source"]["video_id"] for h in hits})
        metadata_map = await self._fetch_metadata(video_ids)

        documents: list[Document] = []
        for hit in hits:
            src = hit["_source"]
            video_id = src["video_id"]
            meta = metadata_map.get(video_id, {})
            documents.append(
                Document(
                    page_content=src.get("content", ""),
                    metadata={
                        "video_id": video_id,
                        "parent_video_id": src.get("parent_video_id", video_id),
                        "lang": src.get("lang", "en"),
                        "title": meta.get("title", ""),
                        "channel": meta.get("channel", ""),
                        "channel_id": src.get("channel_id", ""),
                        "upload_date": meta.get("upload_date", ""),
                        "webpage_url": meta.get("webpage_url", ""),
                        "chunk_index": src.get("chunk_index"),
                        "total_chunks": src.get("total_chunks"),
                        "source_char_start": src.get("source_char_start"),
                        "source_char_end": src.get("source_char_end"),
                        "part_index": src.get("part_index"),
                        "part_total": src.get("part_total"),
                        "chunking_policy_version": src.get("chunking_policy_version"),
                        "chunk_size_chars": src.get("chunk_size_chars"),
                        "chunk_overlap_chars": src.get("chunk_overlap_chars"),
                        "index_profile_fingerprint": src.get(
                            "index_profile_fingerprint"
                        ),
                        "score": hit["_score"],
                        "source": "elasticsearch",
                    },
                )
            )

        # Keep passage BM25 as the precision-first path. When it returns only
        # a handful of chunks, search full transcripts too: a query can span
        # chunk boundaries, and each fallback result is reduced to a citable
        # excerpt. Prefer videos not already represented by passage hits.
        fallback_threshold = max(2, self.top_k // 2)
        if len(documents) < fallback_threshold:
            try:
                fallback_documents = await self._retrieve_from_full_transcripts(
                    query,
                    channel_ids,
                    search_limit,
                )
            except Exception as error:
                if not documents:
                    raise
                logger.warning(
                    "[ycs:es] transcript fallback failed; preserving %d passage hits (%s)",
                    len(documents),
                    type(error).__name__,
                )
                fallback_documents = []
            represented_videos = {
                str(
                    document.metadata.get("parent_video_id")
                    or document.metadata.get("video_id")
                    or ""
                )
                for document in documents
            }
            for document in fallback_documents:
                video_id = str(
                    document.metadata.get("parent_video_id")
                    or document.metadata.get("video_id")
                    or ""
                )
                if video_id and video_id not in represented_videos:
                    documents.append(document)
                    represented_videos.add(video_id)
                if len(documents) >= search_limit:
                    break
        return documents

    async def _retrieve_from_full_transcripts(
        self,
        query: str,
        channel_ids: list[str] | None,
        search_limit: int,
    ) -> list[Document]:
        """Recover lexical candidates when query terms span passage boundaries.

        The passage index remains the primary high-precision path. A miss falls
        back to the full-transcript index, then returns bounded source excerpts
        around query terms so the answerer still receives citable transcript
        text instead of an entire video transcript.
        """
        transcript_query: dict[str, Any] = {
            "multi_match": {
                "query": query,
                "fields": ["content"],
                "type": "best_fields",
            },
        }
        if channel_ids:
            transcript_query = {
                "bool": {
                    "must": [transcript_query],
                    "filter": [{"terms": {"channel_id": channel_ids}}],
                },
            }

        index = infra.elasticsearch.keys.INDEX_TRANSCRIPTIONS
        with infra.elasticsearch.service.operation_span(
            index=index,
            top_k=search_limit,
            channel_filter_count=len(channel_ids) if channel_ids else 0,
            operation="transcript_fallback",
        ):
            response = await self.es.search(
                index=index,
                query=transcript_query,
                size=search_limit,
                _source=[
                    "video_id",
                    "parent_video_id",
                    "channel_id",
                    "lang",
                    "content",
                    "part_index",
                    "part_total",
                ],
            )

        hits = response.get("hits", {}).get("hits", [])
        if not hits:
            return []

        video_ids = [
            str(hit.get("_source", {}).get("video_id") or "")
            for hit in hits
            if hit.get("_source", {}).get("video_id")
        ]
        metadata_map = await self._fetch_metadata(video_ids)
        documents: list[Document] = []
        for hit in hits:
            source = hit.get("_source") or {}
            video_id = str(source.get("video_id") or "")
            content = str(source.get("content") or "")
            if not video_id or not content:
                continue
            excerpt, char_start, char_end = domain.query_excerpt(content, query)
            metadata = metadata_map.get(video_id, {})
            documents.append(
                Document(
                    page_content=excerpt,
                    metadata={
                        "video_id": video_id,
                        "parent_video_id": source.get("parent_video_id") or video_id,
                        "lang": source.get("lang", "en"),
                        "title": metadata.get("title", ""),
                        "channel": metadata.get("channel", ""),
                        "channel_id": source.get("channel_id", ""),
                        "upload_date": metadata.get("upload_date", ""),
                        "webpage_url": metadata.get("webpage_url", ""),
                        "source_char_start": char_start,
                        "source_char_end": char_end,
                        "part_index": source.get("part_index"),
                        "part_total": source.get("part_total"),
                        "score": hit.get("_score", 0.0),
                        "retrieval_level": "full_transcript_fallback",
                        "source": "elasticsearch",
                    },
                )
            )
        logger.info(
            "[ycs:es] passage miss fallback hits=%d query_chars=%d",
            len(documents),
            len(query),
        )
        return documents

    async def _fetch_metadata(self, video_ids: list[str]) -> dict:
        """Secondary fetch from the metadata index — the passage
        index carries video_id (denormalized) + lang + content +
        channel_id, so titles / channels / upload_date / urls live in
        the separate metadata index.

        2026-09-16 fix: delegates to `domains.ycs.ingestion.source.indexes.qdrant_index.service
        .fetch_metadata_from_es` instead of querying `INDEX_METADATA`
        by the raw ids directly — a split video's transcript hits
        carry the PARTITION id (`"XYZ#p3"`), which has no metadata doc
        of its own (yt-dlp metadata is written once per real video).
        The old direct `{"ids": {"values": video_ids}}` query silently
        came back empty for every partition hit, showing "(untitled)"
        / "Unknown channel" on every ES-sourced citation for a split
        video. Same shape in, same shape out — the shared helper
        already does the partition→parent resolution (see its
        docstring)."""
        if not video_ids:
            return {}
        with infra.elasticsearch.service.operation_span(
            index=infra.elasticsearch.keys.INDEX_METADATA,
            top_k=len(video_ids),
            operation="metadata_lookup",
        ):
            return await domains.ycs.ingestion.source.indexes.qdrant_index.service.fetch_metadata_from_es(
                self.es, video_ids
            )


# Qdrant — dense + sparse RRF hybrid retriever (Phase 2)
class QdrantHybridRetriever:
    """Dense (the Settings-page-configured embedding endpoint — see
    `domains/settings/embeddings`) + Sparse (`FastEmbedSparse("Qdrant/bm25")`)
    fused in one query. Replaces ES full-text on the hot path — dense
    catches semantic matches, sparse catches keyword matches, RRF blends
    the two ranked lists.

    Imperative Shell: ONE Qdrant call with `Prefetch` per vector type +
    `FusionQuery(fusion=Fusion.RRF)`. Qdrant internally fuses dense +
    sparse scores using Reciprocal Rank Fusion — no manual RRF code on
    our side."""

    def __init__(
        self,
        qdrant: infra.qdrant.service.AsyncQdrantClient,
        dense_embeddings: Embeddings,
        sparse_embeddings: infra.qdrant.service.FastEmbedSparse,
        top_k: int = params.QDRANT_DEFAULT_TOP_K,
        es_client: infra.elasticsearch.service.AsyncElasticsearch | None = None,
    ) -> None:
        self.qdrant = qdrant
        self.dense_embeddings = dense_embeddings
        self.sparse_embeddings = sparse_embeddings
        self.top_k = top_k
        # 2026-09-16: optional — only used to backfill title/channel on
        # points whose PAYLOAD has them stored empty (see `retrieve()`'s
        # post-fetch patch below). `None` (e.g. tests) just skips that
        # step; nothing else here depends on it.
        self.es_client = es_client

    async def retrieve(
        self,
        query: str,
        channel_ids: list[str] | None = None,
        *,
        candidate_limit: int | None = None,
    ) -> list[Document]:
        # Two query-side vectors, one Qdrant call. Each Prefetch over-
        # fetches at twice the requested candidate limit so RRF has
        # headroom to reorder before the final truncation.
        search_limit = min(
            params.RRF_MAX_DOCUMENTS,
            max(self.top_k, int(candidate_limit or self.top_k)),
        )
        dense_vector = await self.dense_embeddings.aembed_query(query)
        sparse_vector = self.sparse_embeddings.embed_query(query)

        # PRE-filter (not post-filter) — applied during the vector
        # search itself per Qdrant best practice.
        query_filter: infra.qdrant.service.models.Filter | None = None
        if channel_ids:
            query_filter = infra.qdrant.service.models.Filter(
                must=[
                    infra.qdrant.service.models.FieldCondition(
                        key="channel_id",
                        match=infra.qdrant.service.models.MatchAny(any=channel_ids),
                    ),
                ],
            )

        prefetch: list[infra.qdrant.service.models.Prefetch] = [
            infra.qdrant.service.models.Prefetch(
                query=dense_vector,
                using="dense",
                limit=search_limit * 2,
                filter=query_filter,
            ),
        ]
        if sparse_vector is not None:
            prefetch.append(
                infra.qdrant.service.models.Prefetch(
                    query=infra.qdrant.service.models.SparseVector(
                        indices=sparse_vector.indices,
                        values=sparse_vector.values,
                    ),
                    using="sparse",
                    limit=search_limit * 2,
                    filter=query_filter,
                ),
            )

        with infra.qdrant.service.operation_span(
            collection=domains.ycs.ingestion.source.indexes.qdrant_index.params.QDRANT_COLLECTION,
            top_k=search_limit,
            channel_filter_count=len(channel_ids) if channel_ids else 0,
        ):
            results = await self.qdrant.query_points(
                collection_name=domains.ycs.ingestion.source.indexes.qdrant_index.params.QDRANT_COLLECTION,
                prefetch=prefetch,
                query=infra.qdrant.service.models.FusionQuery(
                    fusion=infra.qdrant.service.models.Fusion.RRF
                ),
                limit=search_limit,
                with_payload=True,
                # 2026-09-15 (SOTA follow-up): explicit search-time
                # exploration. Server default `ef == ef_construct`
                # couples search to build quality; 128 is the
                # benchmarked probe value (recall climbs, latency
                # flat at our scale). No-op today: 72 points sit
                # under full_scan_threshold, so this is exact scan —
                # it takes effect automatically as the corpus grows
                # past 10k points toward HNSW. (1.16.1 names this
                # `search_params`; per-prefetch `params` left default.)
                search_params=infra.qdrant.service.models.SearchParams(hnsw_ef=128),
            )

        documents: list[Document] = []
        for point in results.points:
            payload = point.payload or {}
            documents.append(
                Document(
                    page_content=payload.get("content", ""),
                    metadata={
                        "video_id": payload.get("video_id", ""),
                        "parent_video_id": (
                            payload.get("parent_video_id")
                            or domains.ycs.ingestion.source.domain.parent_video_id(
                                str(payload.get("video_id") or "")
                            )
                        ),
                        "chunk_index": payload.get("chunk_index", 0),
                        "title": payload.get("title", ""),
                        "channel": payload.get("channel", ""),
                        "channel_id": payload.get("channel_id", ""),
                        "upload_date": payload.get("upload_date", ""),
                        "webpage_url": payload.get("webpage_url", ""),
                        "lang": payload.get("lang", "en"),
                        "score": point.score,
                        "source": "qdrant_hybrid",
                    },
                )
            )
        await self._backfill_missing_metadata(documents)
        return documents

    async def _backfill_missing_metadata(
        self,
        documents: list[Document],
    ) -> None:
        """Patch citation metadata for any document whose Qdrant
        payload has one or more fields stored empty — live-
        verified on the running cluster: split-video chunk points
        (`video_id="XYZ#p3"`) carry `title=""`/`channel=""` baked in
        from an ingestion run that predates `fetch_metadata_from_es`'s
        partition→parent resolution (their content hasn't changed
        since, so the content-hash-skip in `ingest_to_qdrant` means a
        normal re-ingest never re-embeds/re-upserts them — the stale
        payload persists indefinitely). Re-deriving at RETRIEVAL time
        instead of only fixing future writes means every ALREADY-
        INGESTED video gets correct citations immediately, no backfill
        migration needed, and it's a no-op the instant a point does
        carry real values.

        No-op when `es_client` wasn't wired in, or nothing's missing —
        the common case costs one dict comprehension over an already-
        small `documents` list."""
        if self.es_client is None:
            return
        missing_ids = [
            doc.metadata["video_id"]
            for doc in documents
            if doc.metadata.get("video_id")
            and any(
                not doc.metadata.get(field)
                for field in ("title", "channel", "upload_date", "webpage_url")
            )
        ]
        if not missing_ids:
            return
        fetched = await domains.ycs.ingestion.source.indexes.qdrant_index.service.fetch_metadata_from_es(
            self.es_client, missing_ids
        )
        for doc in documents:
            vid = doc.metadata.get("video_id")
            meta = fetched.get(vid)
            if not meta:
                continue
            doc.metadata["title"] = meta.get("title") or doc.metadata["title"]
            doc.metadata["channel"] = meta.get("channel") or doc.metadata["channel"]
            doc.metadata["upload_date"] = (
                meta.get("upload_date") or doc.metadata["upload_date"]
            )
            doc.metadata["webpage_url"] = (
                meta.get("webpage_url") or doc.metadata["webpage_url"]
            )


# Neo4j — graph-traversal retriever (Phase 3)
class _Neo4jExtractionError(Exception):
    """LLM entity extraction failed (provider error) — distinct from
    'no entities found', so callers can break the arm for the rest of
    the request instead of re-burning 60s+ per rewrite round."""


# Live entity inventory (surface forms) — process-level cache with TTL,
# shared by every request on this worker. One indexed scan per worker
# per TTL window, not per query.
_inventory_cache: dict = {"ts": 0.0, "items": []}


def fetch_entity_inventory(graph: infra.neo4j.service.Neo4jGraph) -> list[str]:
    """Distinct `__Entity__` surface forms in this YCS graph, for the
    extraction prompt's prefer-exact-spellings hint (2026-09-16).

    Historical list-valued ids resolve
    to their head element; empties dropped; capped at
    `INVENTORY_MAX_IDS`. Any Cypher failure → [] (extraction proceeds
    unhinted — the exact->CONTAINS tiers are the real safety net, this
    hint only steers spelling)."""
    now = time.monotonic()
    if now - _inventory_cache["ts"] < params.INVENTORY_TTL_S:
        return list(_inventory_cache["items"])
    try:
        rows = graph.query(
            f"MATCH (e:__Entity__:{domains.ycs.source.source.indexes.neo4j_index.params.SOURCE_LABEL}) "
            "WHERE e.id IS NOT NULL "
            "WITH CASE WHEN valueType(e.id) STARTS WITH 'LIST' "
            "THEN head(e.id) ELSE e.id END AS eid "
            "WHERE eid IS NOT NULL AND trim(toString(eid)) <> '' "
            "RETURN DISTINCT toString(eid) AS name "
            "LIMIT $limit",
            params={"limit": params.INVENTORY_MAX_IDS},
        )
        items = [r["name"] for r in rows if r.get("name")]
        _inventory_cache["ts"] = now
        _inventory_cache["items"] = items
        return list(items)
    except Exception as e:
        logger.warning(
            f"[ycs:neo4j] inventory fetch failed (unhinted extraction): "
            f"{type(e).__name__}: {str(e)[:150]}"
        )
        return list(_inventory_cache["items"])


# Cypher fragments — kept at module scope (not `params.py`) because
# they're tightly coupled to the traversal queries below and never
# imported elsewhere.

# Name of the trigram TEXT index backing the CONTAINS fallback tier
# (see `_traverse_graph`). Created lazily, once per worker process.
_TEXT_INDEX_NAME = "ycs_entity_id_text"
_text_index_ready = False


def _ensure_entity_text_index(graph: infra.neo4j.service.Neo4jGraph) -> None:
    """Best-effort `CREATE TEXT INDEX ... IF NOT EXISTS` on `:__Entity__(id)`.

    2026-09-16: the CONTAINS fallback tier is correct without any index
    (label scan + filter over a few hundred nodes is milliseconds), but a
    trigram TEXT index lets the planner turn it into an index probe as the
    graph grows. Runs once per worker process; any failure is swallowed —
    the fallback query runs identically with or without it."""
    global _text_index_ready
    if _text_index_ready:
        return
    try:
        graph.query(
            f"CREATE TEXT INDEX {_TEXT_INDEX_NAME} IF NOT EXISTS "
            f"FOR (e:__Entity__) ON (e.id)"
        )
        _text_index_ready = True
    except Exception as e:
        logger.warning(
            f"[ycs:neo4j] text-index ensure failed "
            f"(fallback still runs unindexed): "
            f"{type(e).__name__}: {str(e)[:150]}"
        )


# Older graph imports can contain list-valued entity IDs (e.g.
# `['Dubai', 'UAE']`) — the `valueType` check normalizes them to their
# first element. Neo4j-5+ syntax.
_NORMALIZE_ID = (
    'CASE WHEN valueType(e.id) STARTS WITH "LIST" THEN head(e.id) ELSE e.id END'
)
_NORMALIZE_NEIGHBOR_ID = (
    'CASE WHEN valueType(neighbor.id) STARTS WITH "LIST" '
    "THEN head(neighbor.id) ELSE neighbor.id END"
)


class Neo4jRetriever:
    """Entity-aware retrieval for graph relationship and corpus queries.

    The retrieval service runs its source arms in parallel.

    Two-step pipeline:
      1. LLM extracts entity names from the user question
         (`prompts.ENTITY_EXTRACTION_PROMPT` → `schemas.ExtractedEntities`).
      2. Cypher traversal finds:
           (a) Documents/Videos DIRECTLY linked to those entities, and
           (b) one-hop neighbors (entities connected to the matched ones).
         Both branches UNION'd into a single result set, deduplicated."""

    def __init__(
        self,
        neo4j_graph: infra.neo4j.service.Neo4jGraph,
        llm: Any,
        top_k: int = params.NEO4J_DEFAULT_TOP_K,
        es_client: infra.elasticsearch.service.AsyncElasticsearch | None = None,
    ) -> None:
        self.graph = neo4j_graph
        self.llm = llm
        self.es_client = es_client
        self.top_k = top_k

    async def retrieve(
        self,
        query: str,
        channel_ids: list[str] | None = None,
        *,
        scope_query: str | None = None,
        channel_video_ids: list[str] | None = None,
    ) -> tuple[list[Document], str]:
        """Returns (documents, status) where status is one of:
        "ok" (docs found), "no_entities" (nothing to look up — not a
        failure), "extraction_failed" (LLM error — provider-side, likely
        to persist across rewrite rounds of the same request),
        "traversal_failed" (Cypher error). The status lets retrieval
        tell a dead arm from an empty one (2026-09-15 per-request arm
        breaker)."""
        effective_scope = scope_query or query
        resolved_video_ids = channel_video_ids
        if channel_ids and resolved_video_ids is None:
            try:
                resolved_video_ids = await self._video_ids_for_channels(channel_ids)
            except Exception as error:
                logger.warning(
                    "[ycs:neo4j] channel-to-video lookup failed: %s: %s",
                    type(error).__name__,
                    str(error)[:200],
                )
                return [], "traversal_failed"
            if not resolved_video_ids:
                logger.info(
                    "[ycs:neo4j] no metadata video IDs resolved for channel_ids=%s; "
                    "returning no graph matches to preserve channel scope",
                    channel_ids[:8],
                )
                return [], "no_entities"

        if channel_ids and not resolved_video_ids:
            # Channel scoping is resolved through the canonical metadata index.
            # Older graph documents may not have channel_id, so an unresolved
            # selection must never fall through to an unscoped graph query.
            return [], "no_entities"

        if domain.asks_for_corpus_wide_coverage(
            effective_scope
        ) or domain.asks_for_channel_comparison(effective_scope):
            try:
                documents = self._retrieve_corpus_graph(
                    resolved_video_ids or [],
                    require_recurring=domain.asks_for_corpus_wide_coverage(
                        effective_scope
                    ),
                )
            except Exception as error:
                logger.warning(
                    "[ycs:neo4j] corpus graph retrieval failed: %s: %s",
                    type(error).__name__,
                    str(error)[:200],
                )
                return [], "traversal_failed"
            await self._attach_video_metadata(documents)
            return documents[: self.top_k * 3], ("ok" if documents else "no_entities")

        try:
            entities = await self._extract_entities(query)
        except _Neo4jExtractionError:
            return [], "extraction_failed"
        if not entities:
            entities = domain.entity_tokens(query)[:8]
            if not entities:
                return [], "no_entities"
        try:
            documents = self._traverse_graph(
                entities,
                channel_ids,
                resolved_video_ids,
            )
            if not documents:
                lexical_terms = domain.entity_tokens(query)
                if lexical_terms and lexical_terms != entities:
                    logger.info(
                        "[ycs:neo4j] extracted entities had no graph matches; "
                        "retrying with query terms=%s",
                        lexical_terms[:8],
                    )
                    documents = self._traverse_graph(
                        lexical_terms[:8],
                        channel_ids,
                        resolved_video_ids,
                    )
        except Exception as e:
            logger.warning(
                f"[ycs:neo4j] traversal failed: {type(e).__name__}: {str(e)[:200]}"
            )
            return [], "traversal_failed"
        await self._attach_video_metadata(documents)
        return documents[: self.top_k], ("ok" if documents else "no_entities")

    async def _video_ids_for_channels(self, channel_ids: list[str]) -> list[str]:
        """Resolve selected channels to canonical video IDs via metadata ES.

        Older YCS graph source Documents store video IDs and channel names but
        not channel IDs. The metadata index is the canonical mapping, so this
        keeps channel filters correct for already-indexed graph data.
        """
        if not self.es_client or not channel_ids:
            return []
        index = infra.elasticsearch.keys.INDEX_METADATA
        with infra.elasticsearch.service.operation_span(
            index=index,
            top_k=10_000,
            channel_filter_count=len(channel_ids),
            operation="channel_video_ids",
        ):
            response = await self.es_client.search(
                index=index,
                query={"terms": {"channel_id": channel_ids}},
                size=10_000,
                _source=["id"],
            )
        return list(
            dict.fromkeys(
                str(hit.get("_id") or (hit.get("_source") or {}).get("id") or "")
                for hit in response.get("hits", {}).get("hits", [])
                if hit.get("_id") or (hit.get("_source") or {}).get("id")
            )
        )

    def _retrieve_corpus_graph(
        self,
        channel_video_ids: list[str],
        *,
        require_recurring: bool = False,
    ) -> list[Document]:
        """Rank source-grounded graph concepts by video/channel coverage.

        YCS ingestion stores transcript source documents as ``:Document``
        nodes linked to extracted ``:__Entity__`` nodes with ``:MENTIONS``.
        Channel filters use canonical video IDs from the metadata index because
        older graph documents may not contain ``channel_id``.
        """
        aggregate_query = (
            "CALL { "
            f"MATCH (scope:Document:{domains.ycs.source.source.indexes.neo4j_index.params.SOURCE_LABEL}) "
            "WHERE scope.video_id IS NOT NULL "
            "AND (size($channel_video_ids) = 0 OR scope.video_id IN $channel_video_ids "
            "OR scope.parent_video_id IN $channel_video_ids) "
            "RETURN count(DISTINCT coalesce(scope.parent_video_id, scope.video_id)) AS scope_video_count "
            "} "
            f"MATCH (d:Document:{domains.ycs.source.source.indexes.neo4j_index.params.SOURCE_LABEL})-[:MENTIONS]->"
            f"(e:__Entity__:{domains.ycs.source.source.indexes.neo4j_index.params.SOURCE_LABEL}) "
            "WHERE e.id IS NOT NULL AND d.video_id IS NOT NULL "
            "AND (size($channel_video_ids) = 0 OR d.video_id IN $channel_video_ids "
            "OR d.parent_video_id IN $channel_video_ids) "
            "WITH scope_video_count, e, coalesce(d.channel, 'Unknown channel') AS channel_key, "
            "count(DISTINCT coalesce(d.parent_video_id, d.video_id)) AS channel_video_count, "
            "collect(DISTINCT coalesce(d.parent_video_id, d.video_id))"
            "[0..$samples_per_channel] AS sample_video_ids "
            "WITH scope_video_count, e, collect({channel: channel_key, video_count: channel_video_count, "
            "sample_video_ids: sample_video_ids}) AS per_channel "
            "WITH scope_video_count, e, per_channel, size(per_channel) AS channel_count, "
            "reduce(total = 0, item IN per_channel | total + item.video_count) AS video_count "
            "WHERE NOT $require_recurring OR video_count >= 2 "
            "RETURN toString(e.id) AS entity_id, "
            "coalesce(e.name, toString(e.id)) AS entity_name, "
            "coalesce(e.entity_type, [label IN labels(e) "
            "WHERE NOT label IN ['__Entity__', 'COELHONexus', 'YCS']][0], '') AS entity_type, "
            "labels(e) AS entity_labels, channel_count, video_count, scope_video_count, per_channel "
            "ORDER BY channel_count DESC, video_count DESC, entity_name ASC "
            "LIMIT $limit"
        )
        with infra.neo4j.service.query_span(
            operation="corpus_topic_coverage",
            statement_summary="Rank YCS graph entities by video and channel coverage",
        ):
            entity_rows = self.graph.query(
                aggregate_query,
                params={
                    "channel_video_ids": channel_video_ids,
                    "require_recurring": require_recurring,
                    # Corpus-wide answers need evidence from every video in
                    # small libraries. Two samples silently excluded the
                    # third video in a three-video corpus. Keep this bounded
                    # for large channels while covering the common small scope.
                    "samples_per_channel": min(max(3, self.top_k), 12),
                    "limit": self.top_k,
                },
            )

        entities_by_id: dict[str, dict[str, Any]] = {}
        sample_video_ids: list[str] = []
        for row in entity_rows:
            entity_id = str(row.get("entity_id") or "")
            if not entity_id:
                continue
            entities_by_id[entity_id] = row
            for channel in row.get("per_channel") or []:
                if not isinstance(channel, dict):
                    continue
                sample_video_ids.extend(
                    str(video_id)
                    for video_id in channel.get("sample_video_ids") or []
                    if video_id
                )
        sample_video_ids = list(dict.fromkeys(sample_video_ids))
        if not sample_video_ids:
            return []

        evidence_query = (
            f"MATCH (d:Document:{domains.ycs.source.source.indexes.neo4j_index.params.SOURCE_LABEL})-[:MENTIONS]->"
            f"(e:__Entity__:{domains.ycs.source.source.indexes.neo4j_index.params.SOURCE_LABEL}) "
            "WHERE toString(e.id) IN $entity_ids "
            "AND coalesce(d.parent_video_id, d.video_id) IN $sample_video_ids "
            "WITH toString(e.id) AS entity_id, "
            "coalesce(d.parent_video_id, d.video_id) AS parent_video_id, "
            "d.video_id AS video_id, coalesce(d.channel, '') AS channel, "
            "coalesce(d.text, '') AS text "
            "ORDER BY entity_id, parent_video_id, video_id "
            "WITH entity_id, parent_video_id, "
            "collect({video_id: video_id, channel: channel, text: text})[0] AS sample "
            "RETURN entity_id, sample.video_id AS video_id, parent_video_id, "
            "sample.channel AS channel, sample.text AS text "
            "ORDER BY entity_id, channel, parent_video_id "
            "LIMIT $evidence_limit"
        )
        with infra.neo4j.service.query_span(
            operation="corpus_topic_evidence",
            statement_summary="Fetch bounded transcript evidence for ranked YCS graph entities",
        ):
            evidence_rows = self.graph.query(
                evidence_query,
                params={
                    "entity_ids": list(entities_by_id),
                    "sample_video_ids": sample_video_ids,
                    "evidence_limit": min(params.RRF_MAX_DOCUMENTS, self.top_k * 12),
                },
            )

        documents: list[Document] = []
        for evidence in evidence_rows:
            entity_id = str(evidence.get("entity_id") or "")
            entity = entities_by_id.get(entity_id) or {}
            entity_name = str(entity.get("entity_name") or entity_id)
            entity_type = str(entity.get("entity_type") or "Concept")
            video_count = int(entity.get("video_count") or 0)
            channel_count = int(entity.get("channel_count") or 0)
            scope_video_count = int(entity.get("scope_video_count") or 0)
            video_id = str(evidence.get("video_id") or "")
            content = str(evidence.get("text") or "").strip()
            if not video_id or not content:
                continue
            snippet, _, _ = domain.query_excerpt(content, entity_name)
            page_content = (
                f"Graph concept: {entity_name} ({entity_type}); "
                f"mentioned in {video_count} videos across {channel_count} channels "
                f"within an indexed graph scope of {scope_video_count} videos.\n"
                f"Transcript evidence: {snippet}"
            )
            documents.append(
                Document(
                    page_content=page_content,
                    metadata={
                        "video_id": video_id,
                        "parent_video_id": evidence.get("parent_video_id") or video_id,
                        "channel": evidence.get("channel") or "",
                        "entity_id": entity_id,
                        "entity_name": entity_name,
                        "entity_type": entity_type,
                        "graph_video_count": video_count,
                        "graph_channel_count": channel_count,
                        "graph_scope_video_count": scope_video_count,
                        "source": "neo4j_graph",
                        "match_type": "corpus_topic_coverage",
                    },
                )
            )
        return documents

    async def _attach_video_metadata(self, documents: list[Document]) -> None:
        """Hydrate citation metadata from YCS's canonical video index."""
        if not self.es_client or not documents:
            return
        video_ids = list(
            dict.fromkeys(
                str(document.metadata.get("video_id") or "")
                for document in documents
                if document.metadata.get("video_id")
            )
        )
        if not video_ids:
            return
        try:
            metadata = await domains.ycs.ingestion.source.indexes.qdrant_index.service.fetch_metadata_from_es(
                self.es_client,
                video_ids,
            )
        except Exception as error:
            logger.info(
                "[ycs:neo4j] video metadata enrichment unavailable: %s",
                type(error).__name__,
            )
            return
        for document in documents:
            video_id = str(document.metadata.get("video_id") or "")
            value = metadata.get(video_id) or {}
            for key in ("title", "channel", "channel_id", "upload_date", "webpage_url"):
                if value.get(key):
                    document.metadata[key] = value[key]

    async def _extract_entities(self, query: str) -> list[str]:
        """Structured-output LLM call. Failures degrade to `[]` so the
        sibling retrieval sources still produce results.

        2026-09-15: wrapped in `resilient_ainvoke` (30s × 2, transient
        only) — this was the last unguarded LLM call on the retrieval
        path; a hang here stalled the whole gather with no bound."""
        # Broad corpus questions have no useful entity anchor for graph
        # traversal. Skip the extraction call instead of asking the model
        # to turn words like "themes" and "videos" into graph entities.
        if not domain.entity_tokens(query):
            return []
        # default `method="json_schema"` — see
        # `rag/standard/nodes/hallucination/node.py` for the rationale.
        chain = prompts.ENTITY_EXTRACTION_PROMPT | self.llm.with_structured_output(
            schemas.ExtractedEntities,
            include_raw=True,
        )
        try:
            domains.settings.llm_counter.service.set_node(node="neo4j_entity_extract")
            # Provide only relevant graph spellings. The previous full
            # inventory prompt led the extractor to return broad lists of
            # unrelated graph vocabulary for generic questions.
            known = domain.relevant_entity_hints(
                query,
                fetch_entity_inventory(self.graph),
            )
            hint = (
                "Relevant graph-name candidates (use only when they match "
                "the question):\n" + "\n".join(f"- {name}" for name in known)
                if known
                else ""
            )
            payload = {"query": query, "known_entities": hint}

            async def invoke() -> Any:
                started_at = time.monotonic()
                try:
                    result = await asyncio.wait_for(
                        chain.ainvoke(payload),
                        timeout=30.0,
                    )
                except Exception as error:
                    outcome = (
                        "timeout"
                        if isinstance(error, TimeoutError)
                        or "timeout" in (type(error).__name__ + str(error)).casefold()
                        else "error"
                    )
                    domains.settings.observability.service.record_gen_ai_call(
                        operation="chat",
                        model=domains.settings.chat.service.ENDPOINT.model,
                        outcome=outcome,
                        duration_s=time.monotonic() - started_at,
                    )
                    raise
                usage = domains.settings.llm_counter.domain.extract_usage(result)
                model = usage.model or "unknown"
                await domains.settings.llm_counter.service.bump_current_call(
                    usage=usage,
                    model=model,
                )
                domains.settings.observability.service.record_gen_ai_call(
                    operation="chat",
                    model=model,
                    outcome="ok",
                    duration_s=time.monotonic() - started_at,
                    input_tokens=usage.tokens_in or None,
                    output_tokens=usage.tokens_out or None,
                )
                return result

            result = await domains.settings.chat.service.resilient_ainvoke(
                invoke,
                attempts=2,
                wait_base_s=domains.ycs.ask.ai.params.RETRY.wait_base_s,
                max_wait_s=domains.ycs.ask.ai.params.RETRY.max_wait_s,
                retry_if=domains.ycs.ask.ai.domain.is_transient_model_error,
            )
            raw_entities = domain.entity_values_from_result(result)
            if raw_entities is None:
                raise ValueError(
                    "entity extraction returned no supported structured payload"
                )
            entities = domain.clean_extracted_entities(raw_entities, query)
            logger.info(f"[ycs:neo4j] extracted entities: {entities}")
            return entities
        except Exception as e:
            logger.warning(
                f"[ycs:neo4j] entity extraction failed: "
                f"{type(e).__name__}: {str(e)[:200]}"
            )
            raise _Neo4jExtractionError(str(e)[:200]) from e

    def _traverse_graph(
        self,
        entities: list[str],
        channel_ids: list[str] | None = None,
        channel_video_ids: list[str] | None = None,
    ) -> list[Document]:
        """Two-tier entity lookup (2026-09-16):

        Tier 1 — exact: `toLower(eid) IN $entities` (unchanged legacy
        behavior, cheapest when the extractor nails the surface form).
        Tier 2 — substring fallback, only when tier 1 returns nothing:
        `any(pat IN $entities WHERE toLower(eid) CONTAINS pat)`, so
        "offshore strategies" still finds a node id "offshore" instead of
        yielding zero docs. Short patterns (<3 chars) are dropped from
        tier 2 — a 1-2 char CONTAINS matches nearly everything and would
        trade a clean miss for noise. First non-empty tier wins; an empty
        tier 2 returns [] exactly as before (caller maps it to
        "no_entities", never an error)."""
        if not entities:
            return []
        entity_patterns = [e.lower() for e in entities]
        documents = self._lookup(
            entity_patterns,
            channel_ids,
            channel_video_ids or [],
            fuzzy=False,
        )
        if documents:
            return documents
        pats = [p for p in entity_patterns if len(p) >= 3]
        if not pats:
            return []
        logger.info(
            f"[ycs:neo4j] exact matched 0 for {entity_patterns!r} — "
            f"retrying CONTAINS fallback"
        )
        _ensure_entity_text_index(self.graph)
        return self._lookup(
            pats,
            channel_ids,
            channel_video_ids or [],
            fuzzy=True,
        )

    def _lookup(
        self,
        entity_patterns: list[str],
        channel_ids: list[str] | None,
        channel_video_ids: list[str],
        *,
        fuzzy: bool,
    ) -> list[Document]:
        """Cypher UNION query:
          1. Direct entity match
          2. One-hop neighbors:   `MATCH (e)-[r]-(neighbor:__Entity__)`
        Both branches scope source Documents to YCS and use metadata-resolved
        video IDs when `channel_ids` is supplied.
        `fuzzy` switches the entity-match predicate from exact-`IN` to
        substring-`CONTAINS` (tier 2)."""

        channel_filter = ""
        channel_filter_onehop = ""
        if channel_ids:
            channel_filter = (
                "WITH e, eid, doc, v, r, r2 "
                "WHERE (doc IS NOT NULL AND (doc.video_id IN $channel_video_ids "
                "OR doc.parent_video_id IN $channel_video_ids)) "
                "OR (doc IS NULL AND v IS NOT NULL AND v.id IN $channel_video_ids) "
            )
            channel_filter_onehop = (
                "WITH neighbor, doc, v, r, e, eid, nid "
                "WHERE (doc IS NOT NULL AND (doc.video_id IN $channel_video_ids "
                "OR doc.parent_video_id IN $channel_video_ids)) "
                "OR (doc IS NULL AND v IS NOT NULL AND v.id IN $channel_video_ids) "
            )

        cypher_params: dict = {
            "entities": entity_patterns,
            "limit": self.top_k * 2,
            "channel_video_ids": channel_video_ids,
        }
        # Tier predicate: exact-`IN` normally, substring-`CONTAINS` on the
        # fallback pass. `eid` is bound by the preceding WITH in both UNION
        # branches, so one fragment serves both sites.
        entity_pred = (
            "WHERE any(_fpat IN $entities WHERE toLower(toString(eid)) CONTAINS _fpat) "
            if fuzzy
            else "WHERE toLower(toString(eid)) IN $entities "
        )

        try:
            with infra.neo4j.service.query_span(
                operation="entity_lookup",
                statement_summary="MATCH __Entity__ + Document/Video + UNION 1-hop",
            ):
                results = self.graph.query(
                    # 1) Direct entity match + source documents.
                    f"MATCH (e:__Entity__:{domains.ycs.source.source.indexes.neo4j_index.params.SOURCE_LABEL}) "
                    "WHERE e.id IS NOT NULL "
                    f"WITH e, ({_NORMALIZE_ID}) AS eid "
                    f"{entity_pred}"
                    f"OPTIONAL MATCH (e)<-[r]-(doc:Document:{domains.ycs.source.source.indexes.neo4j_index.params.SOURCE_LABEL}) "
                    f"OPTIONAL MATCH (e)<-[r2]-(v:Video:{domains.ycs.source.source.indexes.neo4j_index.params.SOURCE_LABEL}) "
                    "WITH e, eid, doc, v, r, r2 " + channel_filter + "RETURN "
                    "  COALESCE(doc.text, toString(eid)) AS content, "
                    "  COALESCE(doc.video_id, v.id, '') AS video_id, "
                    "  COALESCE(doc.parent_video_id, doc.video_id, v.id, '') AS parent_video_id, "
                    "  COALESCE(doc.title, v.title, '') AS title, "
                    "  COALESCE(doc.webpage_url, v.webpage_url, '') AS webpage_url, "
                    "  toString(eid) AS entity_id, "
                    "  type(r) AS relationship, "
                    "  'direct' AS match_type "
                    "LIMIT $limit "
                    "UNION "
                    # 2) One-hop neighbors: entities connected to matched ones.
                    f"MATCH (e:__Entity__:{domains.ycs.source.source.indexes.neo4j_index.params.SOURCE_LABEL}) "
                    "WHERE e.id IS NOT NULL "
                    f"WITH e, ({_NORMALIZE_ID}) AS eid "
                    f"{entity_pred}"
                    f"MATCH (e)-[r]-(neighbor:__Entity__:{domains.ycs.source.source.indexes.neo4j_index.params.SOURCE_LABEL}) "
                    "WHERE e <> neighbor "
                    f"OPTIONAL MATCH (neighbor)<--(doc:Document:{domains.ycs.source.source.indexes.neo4j_index.params.SOURCE_LABEL}) "
                    f"OPTIONAL MATCH (neighbor)<--(v:Video:{domains.ycs.source.source.indexes.neo4j_index.params.SOURCE_LABEL}) "
                    f"WITH neighbor, doc, v, r, e, eid, ({_NORMALIZE_NEIGHBOR_ID}) AS nid "
                    + channel_filter_onehop
                    + "RETURN "
                    "  COALESCE(doc.text, toString(nid) + ' (' + type(r) + ' ' + toString(eid) + ')') AS content, "
                    "  COALESCE(doc.video_id, v.id, '') AS video_id, "
                    "  COALESCE(doc.parent_video_id, doc.video_id, v.id, '') AS parent_video_id, "
                    "  COALESCE(doc.title, v.title, '') AS title, "
                    "  COALESCE(doc.webpage_url, v.webpage_url, '') AS webpage_url, "
                    "  toString(nid) AS entity_id, "
                    "  type(r) AS relationship, "
                    "  'one_hop' AS match_type "
                    "LIMIT $limit",
                    params=cypher_params,
                )
        except Exception as e:
            logger.warning(
                f"[ycs:neo4j] Cypher query failed: {type(e).__name__}: {str(e)[:200]}"
            )
            raise

        seen_content: set[str] = set()
        documents: list[Document] = []
        for row in results:
            content = row.get("content", "")
            video_id = str(row.get("video_id") or "")
            if not content or not video_id or content in seen_content:
                continue
            seen_content.add(content)
            documents.append(
                Document(
                    page_content=content,
                    metadata={
                        "video_id": row.get("video_id", ""),
                        "parent_video_id": row.get("parent_video_id")
                        or row.get("video_id", ""),
                        "channel_id": row.get("channel_id", ""),
                        "title": row.get("title", ""),
                        "webpage_url": row.get("webpage_url", ""),
                        "entity_id": row.get("entity_id", ""),
                        "entity_labels": row.get("entity_labels", []),
                        "relationship": row.get("relationship", ""),
                        "source": "neo4j_graph",
                    },
                )
            )
        return documents


# YCS retrieval and fusion service
async def retrieve_source_detailed_by_query(
    retrievers: dict[str, Any],
    source: str,
    query: str,
    channel_ids: list[str] | None = None,
    extra_queries: list[str] | None = None,
    skip_arms: frozenset[str] | None = None,
    *,
    scope_query: str | None = None,
    top_k: int = params.DEFAULT_TOP_K,
) -> dict[str, Any]:
    """Retrieve one source over planned queries and retain its status."""
    if source not in params.RRF_SOURCE_ORDER:
        raise ValueError(f"unsupported YCS retrieval source: {source}")

    arm = domain.arm_group(source)
    if arm in (skip_arms or frozenset()):
        return {"status": "skipped", "documents_by_query": {}}

    effective_scope = scope_query or query
    broad_scope = domain.asks_for_corpus_wide_coverage(effective_scope)
    channel_comparison = domain.asks_for_channel_comparison(effective_scope)
    source_candidate_limit = top_k
    if (broad_scope or channel_comparison) and source in {"elasticsearch", "qdrant"}:
        source_candidate_limit = min(
            params.RRF_MAX_DOCUMENTS,
            top_k * params.CORPUS_WIDE_CANDIDATE_MULTIPLIER,
        )

    source_retriever = retrievers.get(source)
    if source_retriever is None:
        return {"status": "failed", "documents_by_query": {}}

    queries = domain.query_variants(query, extra_queries)
    resolved_channel_video_ids: list[str] | None = None
    if source == "neo4j" and channel_ids:
        try:
            resolved_channel_video_ids = await source_retriever._video_ids_for_channels(
                channel_ids
            )
        except Exception as error:
            logger.warning(
                "[ycs:retrieval] neo4j channel scope lookup failed: %s: %s",
                type(error).__name__,
                str(error)[:200],
            )
            return {"status": "failed", "documents_by_query": {}}
    if source == "neo4j" and (broad_scope or channel_comparison):
        # Corpus-coverage graph retrieval ranks stored entities by graph-wide
        # or channel coverage; rewritten variants add latency but little recall.
        queries = queries[:1]

    documents_by_query: dict[str, list[Document]] = {}
    failed = False
    document_count = 0
    with infra.opentelemetry.service.client_span(
        f"coelhonexus.ycs.ask.retriever.{source}",
        {
            "coelhonexus.ycs.ask.retriever.top_k": source_candidate_limit,
            "coelhonexus.ycs.ask.retriever.source": source,
        },
        kind=infra.opentelemetry.service.SpanKind.INTERNAL,
    ):

        async def retrieve_one(item: str):
            if source in {"elasticsearch", "qdrant"}:
                return await source_retriever.retrieve(
                    item,
                    channel_ids,
                    candidate_limit=source_candidate_limit,
                )
            return await source_retriever.retrieve(
                item,
                channel_ids,
                scope_query=effective_scope,
                channel_video_ids=resolved_channel_video_ids,
            )

        results = await asyncio.gather(
            *(retrieve_one(item) for item in queries),
            return_exceptions=True,
        )

    for item, result in zip(queries, results, strict=True):
        if isinstance(result, asyncio.CancelledError):
            raise result
        if isinstance(result, BaseException):
            failed = True
            logger.warning(
                "[ycs:retrieval] %s failed: %s: %s",
                source,
                type(result).__name__,
                str(result)[:200],
            )
            continue

        if source == "neo4j" and isinstance(result, tuple):
            source_documents, neo4j_status = result
            if neo4j_status in {"extraction_failed", "traversal_failed"}:
                failed = True
        else:
            source_documents = result

        document_count += len(source_documents)
        if source_documents:
            documents_by_query[item] = source_documents

    status = "ok" if document_count else "failed" if failed else "empty"
    logger.info(
        "[ycs:retrieval] source=%s status=%s hits=%d query_variants=%d variants_with_hits=%d",
        source,
        status,
        document_count,
        len(queries),
        len(documents_by_query),
    )
    return {"status": status, "documents_by_query": documents_by_query}


async def retrieve_sources(
    retrievers: dict[str, Any],
    query: str,
    channel_ids: list[str] | None = None,
    extra_queries: list[str] | None = None,
    skip_arms: frozenset[str] | None = None,
    *,
    scope_query: str | None = None,
    top_k: int = params.DEFAULT_TOP_K,
) -> dict[str, dict[str, Any]]:
    """Retrieve all YCS sources concurrently and preserve per-source status."""
    sources = params.RRF_SOURCE_ORDER
    results = await asyncio.gather(
        *(
            retrieve_source_detailed_by_query(
                retrievers,
                source,
                query,
                channel_ids,
                extra_queries,
                skip_arms,
                scope_query=scope_query or query,
                top_k=top_k,
            )
            for source in sources
        ),
        return_exceptions=True,
    )
    output: dict[str, dict[str, Any]] = {}
    for source, result in zip(sources, results, strict=True):
        if isinstance(result, asyncio.CancelledError):
            raise result
        if isinstance(result, BaseException):
            logger.warning(
                "[ycs:retrieval] %s failed: %s: %s",
                source,
                type(result).__name__,
                str(result)[:200],
            )
            output[source] = {"status": "failed", "documents_by_query": {}}
        else:
            output[source] = result
    return output


def fuse_source_results(
    query: str,
    extra_queries: list[str] | None,
    source_results: dict[str, dict[str, Any]],
    *,
    scope_query: str | None = None,
    top_k: int = params.DEFAULT_TOP_K,
    use_reranker: bool = True,
) -> tuple[list[Document], dict[str, str], dict[str, list[Document]]]:
    """Fuse source rankings and query facets, then rerank the YCS evidence."""
    queries = domain.query_variants(query, extra_queries)
    ranked_by_query: dict[str, dict[str, list[Document]]] = {}
    arm_status: dict[str, str] = {}

    for source in params.RRF_SOURCE_ORDER:
        result = source_results.get(source) or {}
        arm_status[domain.arm_group(source)] = str(result.get("status") or "empty")
        source_documents = result.get("documents_by_query") or {}
        for item, documents in source_documents.items():
            if documents:
                ranked_by_query.setdefault(str(item), {})[source] = documents

    candidate_count = sum(
        len(documents)
        for source_lists in ranked_by_query.values()
        for documents in source_lists.values()
    )
    if not candidate_count:
        return [], arm_status, {}

    candidate_limit = min(params.RRF_MAX_DOCUMENTS, candidate_count)
    query_rankings: list[list[Document]] = []
    documents_by_query: dict[str, list[Document]] = {}
    for item in queries:
        source_lists = ranked_by_query.get(item, {})
        ranked_lists = [
            source_lists[source]
            for source in params.RRF_SOURCE_ORDER
            if source_lists.get(source)
        ]
        weights = [
            params.RRF_SOURCE_WEIGHTS[source]
            for source in params.RRF_SOURCE_ORDER
            if source_lists.get(source)
        ]
        query_documents = domain.fuse_document_rankings(
            ranked_lists,
            list_weights=weights,
            rank_constant=params.RRF_RANK_CONSTANT,
            limit=candidate_limit,
        )
        query_rankings.append(query_documents)
        if query_documents:
            documents_by_query[item] = query_documents[:top_k]

    fused = domain.fuse_document_rankings(
        query_rankings,
        rank_constant=params.RRF_RANK_CONSTANT,
        limit=candidate_limit,
    )
    rerank_candidates = domain.reserve_query_candidates(
        fused,
        documents_by_query,
        queries,
        depth=params.QUERY_DIVERSITY_DEPTH,
        limit=min(candidate_limit, max(top_k, params.RERANK_CANDIDATE_COUNT)),
    )
    effective_scope = scope_query or query
    broad_scope = domain.asks_for_corpus_wide_coverage(effective_scope)
    channel_comparison = domain.asks_for_channel_comparison(effective_scope)
    return (
        _rerank(
            query,
            rerank_candidates,
            top_k=top_k,
            use_reranker=use_reranker,
            diversify_by_video=broad_scope or channel_comparison,
            channel_first=channel_comparison,
        ),
        arm_status,
        documents_by_query,
    )


async def retrieve_detailed_by_query(
    retrievers: dict[str, Any],
    query: str,
    channel_ids: list[str] | None = None,
    extra_queries: list[str] | None = None,
    skip_arms: frozenset[str] | None = None,
    *,
    scope_query: str | None = None,
    top_k: int = params.DEFAULT_TOP_K,
    use_reranker: bool = True,
) -> tuple[list[Document], dict[str, str], dict[str, list[Document]]]:
    """Retrieve, fuse and rerank, retaining a per-query view for graph progress."""
    with infra.opentelemetry.service.client_span(
        "coelhonexus.ycs.ask.retriever.fanout",
        {"coelhonexus.ycs.ask.retriever.top_k": top_k},
        kind=infra.opentelemetry.service.SpanKind.INTERNAL,
    ):
        source_results = await retrieve_sources(
            retrievers,
            query,
            channel_ids,
            extra_queries,
            skip_arms,
            scope_query=scope_query or query,
            top_k=top_k,
        )
        return fuse_source_results(
            query,
            extra_queries,
            source_results,
            scope_query=scope_query,
            top_k=top_k,
            use_reranker=use_reranker,
        )


async def retrieve_detailed(
    retrievers: dict[str, Any],
    query: str,
    channel_ids: list[str] | None = None,
    extra_queries: list[str] | None = None,
    skip_arms: frozenset[str] | None = None,
    *,
    scope_query: str | None = None,
    top_k: int = params.DEFAULT_TOP_K,
    use_reranker: bool = True,
) -> tuple[list[Document], dict[str, str]]:
    """Return ranked documents with per-source statuses."""
    documents, arm_status, _ = await retrieve_detailed_by_query(
        retrievers,
        query,
        channel_ids,
        extra_queries,
        skip_arms,
        scope_query=scope_query,
        top_k=top_k,
        use_reranker=use_reranker,
    )
    return documents, arm_status


async def retrieve(
    retrievers: dict[str, Any],
    query: str,
    channel_ids: list[str] | None = None,
    extra_queries: list[str] | None = None,
    *,
    scope_query: str | None = None,
    top_k: int = params.DEFAULT_TOP_K,
) -> list[Document]:
    """Retrieve and fuse YCS Ask evidence across all configured sources."""
    documents, _ = await retrieve_detailed(
        retrievers,
        query,
        channel_ids,
        extra_queries,
        scope_query=scope_query,
        top_k=top_k,
    )
    return documents


def _rerank(
    query: str,
    documents: list[Document],
    *,
    top_k: int,
    use_reranker: bool,
    diversify_by_video: bool = False,
    channel_first: bool = False,
) -> list[Document]:
    """Rerank the high-recall source pool and keep corpus diversity."""
    if not use_reranker or len(documents) <= 1:
        ranked = (
            domain.diversify_video_evidence(
                documents,
                top_k,
                channel_first=channel_first,
            )
            if diversify_by_video
            else documents
        )
        return ranked[:top_k]

    rerank_input = documents
    if diversify_by_video:
        rerank_input = domain.diversity_candidate_pool(
            documents,
            limit=min(len(documents), max(top_k * 3, top_k)),
            channel_first=channel_first,
        )
    try:
        ranked = domains.ycs.ask.ai.reranker.service.rerank_documents(
            query,
            rerank_input,
            top_k=len(rerank_input) if diversify_by_video else top_k,
        )
        if diversify_by_video:
            ranked = domain.diversify_video_evidence(
                ranked,
                top_k,
                channel_first=channel_first,
            )
        return ranked[:top_k]
    except Exception as error:
        logger.warning(
            "[ycs:retrieval] rerank failed (%s: %s); keeping retrieval order",
            type(error).__name__,
            str(error)[:200],
        )
        ranked = (
            domain.diversify_video_evidence(
                rerank_input,
                top_k,
                channel_first=channel_first,
            )
            if diversify_by_video
            else documents
        )
        return ranked[:top_k]
