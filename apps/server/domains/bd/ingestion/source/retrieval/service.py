"""Read evidence directly from the published BD retrieval stores."""

from __future__ import annotations

import json
import re
from typing import Any

import domains
import infra

from . import params, schemas

_WORD_RE = re.compile(r"[\w'-]{2,}", re.UNICODE)
_GRAPH_STOPWORDS = frozenset(
    {
        "a",
        "about",
        "above",
        "after",
        "again",
        "against",
        "all",
        "am",
        "an",
        "and",
        "any",
        "are",
        "as",
        "at",
        "be",
        "because",
        "been",
        "before",
        "being",
        "below",
        "between",
        "both",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "doing",
        "down",
        "during",
        "each",
        "few",
        "for",
        "from",
        "further",
        "had",
        "has",
        "have",
        "having",
        "he",
        "her",
        "here",
        "hers",
        "herself",
        "him",
        "himself",
        "his",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "itself",
        "just",
        "me",
        "more",
        "most",
        "my",
        "myself",
        "no",
        "nor",
        "not",
        "now",
        "of",
        "off",
        "on",
        "once",
        "only",
        "or",
        "other",
        "our",
        "ours",
        "ourselves",
        "out",
        "over",
        "own",
        "same",
        "she",
        "should",
        "so",
        "some",
        "such",
        "than",
        "that",
        "the",
        "their",
        "theirs",
        "them",
        "themselves",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "through",
        "to",
        "too",
        "under",
        "until",
        "up",
        "very",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "who",
        "whom",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
        "yours",
        "yourself",
        "yourselves",
        "author",
        "author's",
        "authors",
        "authors'",
        "conclusion",
        "conclusions",
        "evidence",
        "relationship",
        "relationships",
        "support",
        "supports",
        "supported",
    }
)


def _citation(payload: dict[str, Any], book_id: str, arm: str) -> dict[str, Any]:
    section_path = payload.get("section_path") or []
    section = " › ".join(str(part) for part in section_path if part)
    page = payload.get("processed_page_number", payload.get("page_number"))
    if type(page) is not int or page < 1:
        page_numbers = payload.get("page_numbers") or []
        page = next(
            (item for item in page_numbers if type(item) is int and item > 0), None
        )
    source_type = str(payload.get("source_type") or "book source")
    title = section or (
        f"Page {page}" if page else source_type.replace("_", " ").title()
    )
    return {
        "title": title,
        "url": "",
        "book_id": book_id,
        "page": page,
        "chapter": section,
        "section": section,
        "snippet": str(payload.get("content") or "")[: params.MAX_EVIDENCE_CHARS],
        "source": arm,
    }


async def _retrieve_ingestion_vectors(
    book_id: str,
    query: str,
    index: dict[str, Any],
    top_k: int = params.TOP_K,
    page_range: tuple[int, int] | None = None,
) -> list[dict[str, Any]]:
    collection = index.get("qdrant_collection")
    expected_model = index.get("embedding_model")
    dimensions = index.get("embedding_dimensions")
    if not collection or not expected_model:
        return []
    vectors, model = await domains.settings.embeddings.service.embed_texts_async(
        [query]
    )
    if model != expected_model or not vectors or len(vectors[0]) != dimensions:
        raise ValueError(
            "The configured embedding model does not match this book's retrieval index"
        )
    sparse = infra.qdrant.service.FastEmbedSparse(
        model_name=index.get("qdrant_sparse_model") or params.SPARSE_MODEL_NAME,
    )
    sparse_vector = sparse.embed_query(query)
    models = infra.qdrant.service.models
    scope_conditions = [
        models.FieldCondition(key="book_id", match=models.MatchValue(value=book_id)),
        models.FieldCondition(
            key="agentic_run_id", match=models.MatchValue(value=index["agentic_run_id"])
        ),
        models.FieldCondition(
            key="processed_book_revision",
            match=models.MatchValue(value=index["processed_book_revision"]),
        ),
    ]
    profile_fingerprint = index.get("qdrant_index_profile_fingerprint")
    if isinstance(profile_fingerprint, str) and profile_fingerprint:
        scope_conditions.append(
            models.FieldCondition(
                key="index_profile_fingerprint",
                match=models.MatchValue(value=profile_fingerprint),
            )
        )
    if page_range is not None:
        page_from, page_to = page_range
        scope_conditions.append(
            models.FieldCondition(
                key="processed_page_number",
                range=models.Range(gte=page_from, lte=page_to),
            )
        )
    scope = models.Filter(must=scope_conditions)
    prefetch = [
        models.Prefetch(query=vectors[0], using="dense", limit=top_k * 2, filter=scope)
    ]
    if sparse_vector is not None:
        prefetch.append(
            models.Prefetch(
                query=models.SparseVector(
                    indices=sparse_vector.indices, values=sparse_vector.values
                ),
                using="sparse",
                limit=top_k * 2,
                filter=scope,
            )
        )
    result = await infra.qdrant.service.get_qdrant().query_points(
        collection_name=collection,
        prefetch=prefetch,
        query=models.FusionQuery(fusion=models.Fusion.RRF),
        limit=top_k,
        with_payload=True,
    )
    evidence = []
    for point in result.points:
        payload = dict(point.payload or {})
        content = str(payload.get("content") or "").strip()
        if content:
            evidence.append(
                {
                    "id": f"qdrant:{point.id}",
                    "text": content[: params.MAX_EVIDENCE_CHARS],
                    "score": float(point.score or 0),
                    "source": "qdrant_hybrid",
                    "citation": _citation(payload, book_id, "qdrant_hybrid"),
                }
            )
    return evidence


async def _retrieve_ingestion_full_text(
    book_id: str,
    query: str,
    index: dict[str, Any],
    top_k: int = params.TOP_K,
    page_range: tuple[int, int] | None = None,
) -> list[dict[str, Any]]:
    index_name = (
        index.get("elasticsearch_passage_index")
        or infra.elasticsearch.keys.INDEX_BD_RAG_PASSAGES
    )
    if not index_name:
        return []
    filters = [
        {"term": {"book_id": book_id}},
        {"term": {"agentic_run_id": index["agentic_run_id"]}},
        {"term": {"processed_book_revision": index["processed_book_revision"]}},
    ]
    profile_fingerprint = index.get("qdrant_index_profile_fingerprint")
    if profile_fingerprint:
        filters.append({"term": {"index_profile_fingerprint": profile_fingerprint}})
    index_domain = domains.bd.ingestion.source.indexes.elasticsearch_index.domain
    filters.append(
        {"term": {"book_fingerprint": index_domain.book_fingerprint(book_id)}}
    )
    if page_range is not None:
        page_from, page_to = page_range
        filters.append(
            {
                "range": {"processed_page_number": {"gte": page_from, "lte": page_to}},
            }
        )
    client = infra.elasticsearch.service.new_es()
    try:
        result = await client.search(
            index=index_name,
            size=top_k,
            query={
                "bool": {
                    "must": [
                        {
                            "multi_match": {
                                "query": query,
                                "fields": ["content^2", "section_path.text"],
                                "type": "best_fields",
                            },
                        }
                    ],
                    "filter": filters,
                },
            },
        )
    finally:
        await client.close()
    hits = result.get("hits", {}).get("hits", [])
    evidence = []
    for hit in hits:
        payload = hit.get("_source") or {}
        content = str(payload.get("content") or "").strip()
        if not content:
            continue
        evidence.append(
            {
                "id": f"elasticsearch:{hit.get('_id')}",
                "text": content[: params.MAX_EVIDENCE_CHARS],
                "score": float(hit.get("_score") or 0),
                "source": "elasticsearch_bm25",
                "citation": _citation(payload, book_id, "elasticsearch_bm25"),
            }
        )
    return evidence


async def _retrieve_ingestion_graph(
    book_id: str,
    query: str,
    index: dict[str, Any],
    top_k: int = params.GRAPH_TOP_K,
    intent: schemas.Neo4jQueryIntent | None = None,
    page_range: tuple[int, int] | None = None,
) -> list[dict[str, Any]]:
    intent = intent or schemas.Neo4jQueryIntent()
    explicit_terms = [term.casefold() for term in intent.entity_terms]
    query_terms = [
        word.casefold()
        for word in _WORD_RE.findall(query)
        if word.casefold() not in _GRAPH_STOPWORDS
    ]
    terms = list(dict.fromkeys([*explicit_terms, *query_terms]))[
        : params.MAX_GRAPH_TERMS
    ]
    if not terms:
        return []
    entity_types = list(
        dict.fromkeys(value.casefold() for value in intent.entity_types)
    )
    relationship_terms = list(
        dict.fromkeys(value.casefold() for value in intent.relationship_terms)
    )
    cypher = """
        MATCH (node:COELHONexus:BD)
        WHERE node.book_id = $book_id
          AND node.agentic_run_id = $agentic_run_id
          AND node.processed_book_revision = $revision
          AND node:Entity
          AND ($page_from IS NULL OR EXISTS {
              MATCH (node)-[:BD_SUPPORTED_BY]->
                    (scope_page:COELHONexus:BD:ProcessedPage)
              WHERE scope_page.book_id = $book_id
                AND scope_page.agentic_run_id = $agentic_run_id
                AND scope_page.processed_book_revision = $revision
                AND scope_page.processed_page_number >= $page_from
                AND scope_page.processed_page_number <= $page_to
          })
          AND (size($entity_types) = 0 OR toLower(coalesce(node.entity_type, '')) IN $entity_types)
          AND any(term IN $terms WHERE toLower(coalesce(node.name, '')) CONTAINS term)
        OPTIONAL MATCH (node)-[relationship]-(related:COELHONexus:BD:Entity {
            book_id: $book_id, agentic_run_id: $agentic_run_id,
            processed_book_revision: $revision
        })
        WHERE relationship IS NULL
           OR (relationship.book_id = $book_id
               AND relationship.agentic_run_id = $agentic_run_id
                   AND relationship.processed_book_revision = $revision
                   AND ($page_from IS NULL OR any(page IN coalesce(relationship.processed_page_numbers, [])
                       WHERE page >= $page_from AND page <= $page_to)))
        WITH node,
             collect(DISTINCT CASE
                 WHEN relationship IS NULL THEN null
                 WHEN (
                     size($relationship_terms) = 0
                     OR any(term IN $relationship_terms WHERE
                         toLower(coalesce(relationship.kind, '')) CONTAINS term
                         OR toLower(type(relationship)) CONTAINS term
                     )
                 ) AND (
                     $relationship_direction = 'either'
                     OR ($relationship_direction = 'outgoing' AND startNode(relationship).id = node.id)
                     OR ($relationship_direction = 'incoming' AND endNode(relationship).id = node.id)
                 ) THEN {
                     type: type(relationship), kind: relationship.kind,
                     source: startNode(relationship).name, target: endNode(relationship).name,
                     citations: CASE WHEN $page_from IS NULL THEN relationship.citations ELSE [] END,
                     evidence: CASE WHEN $page_from IS NULL THEN relationship.evidence ELSE [] END,
                     page_numbers: relationship.processed_page_numbers
                 }
             ELSE null END)[..4] AS relationships
        OPTIONAL MATCH (evidence_source:COELHONexus:BD:Entity)-[:BD_HAS_EVIDENCE]->
                       (graph_evidence:COELHONexus:BD:GraphEvidence)-[:BD_EVIDENCE_TARGET]->
                       (evidence_target:COELHONexus:BD:Entity)
        WHERE node.id IN [evidence_source.id, evidence_target.id]
          AND evidence_source.book_id = $book_id
          AND evidence_source.agentic_run_id = $agentic_run_id
          AND evidence_source.processed_book_revision = $revision
          AND evidence_target.book_id = $book_id
          AND evidence_target.agentic_run_id = $agentic_run_id
          AND evidence_target.processed_book_revision = $revision
          AND graph_evidence.book_id = $book_id
          AND graph_evidence.agentic_run_id = $agentic_run_id
          AND graph_evidence.processed_book_revision = $revision
          AND ($page_from IS NULL OR (
              graph_evidence.processed_page_number >= $page_from
              AND graph_evidence.processed_page_number <= $page_to
          ))
        OPTIONAL MATCH (graph_evidence)-[:BD_SUPPORTED_BY]->
                       (evidence_page:COELHONexus:BD:ProcessedPage {
                           book_id: $book_id, agentic_run_id: $agentic_run_id,
                           processed_book_revision: $revision
                       })
        RETURN node.id AS id, node.kind AS kind, node.name AS name,
               node.entity_type AS entity_type, node.page_numbers AS page_numbers,
               node.citations AS citations,
               size([term IN $terms WHERE toLower(coalesce(node.name, '')) CONTAINS term]) AS matched_terms,
               relationships,
               collect(DISTINCT CASE WHEN graph_evidence IS NULL THEN null ELSE {
                   id: graph_evidence.id, source: evidence_source.name,
                   relation: graph_evidence.relation_kind, target: evidence_target.name,
                   quote: graph_evidence.quote,
                   processed_page_number: graph_evidence.processed_page_number,
                   source_page_number: graph_evidence.source_page_number
               } END)[..6] AS graph_evidence
        ORDER BY matched_terms DESC, name ASC, id ASC
        LIMIT $limit
    """
    async with infra.neo4j.service.session(default_access_mode="READ") as session:
        result = await session.run(
            cypher,
            book_id=book_id,
            agentic_run_id=index["agentic_run_id"],
            revision=index["processed_book_revision"],
            terms=terms,
            entity_types=entity_types,
            relationship_terms=relationship_terms,
            relationship_direction=intent.relationship_direction,
            page_from=page_range[0] if page_range is not None else None,
            page_to=page_range[1] if page_range is not None else None,
            limit=top_k,
        )
        rows = await result.data()
    evidence = []
    for row in rows:
        relationships = row.get("relationships") or []
        graph_evidence = row.get("graph_evidence") or []
        details = [str(row.get("name") or ""), str(row.get("entity_type") or "")]
        details.extend(
            f"{item.get('source') or ''} {item.get('kind') or item.get('type') or 'related to'} "
            f"{item.get('target') or ''}"
            for item in relationships
            if isinstance(item, dict) and item.get("target")
        )
        relation_evidence: list[str] = []
        relation_citations: list[dict[str, Any]] = []
        for item in graph_evidence:
            if not isinstance(item, dict):
                continue
            source_name = str(item.get("source") or "")
            relation_name = str(item.get("relation") or "related to")
            target_name = str(item.get("target") or "")
            if source_name or target_name:
                details.append(f"{source_name} {relation_name} {target_name}".strip())
            quote_value = str(item.get("quote") or "").strip()
            if quote_value:
                relation_evidence.append(quote_value)
            relation_citations.append(
                {
                    "processed_page_number": item.get("processed_page_number"),
                    "source_page_number": item.get("source_page_number"),
                    "quote": quote_value,
                }
            )
        for relationship in relationships:
            if not isinstance(relationship, dict):
                continue
            evidence_values = relationship.get("evidence") or []
            if isinstance(evidence_values, str):
                evidence_values = [evidence_values]
            relation_evidence.extend(
                str(value)
                for value in evidence_values
                if isinstance(value, str) and value.strip()
            )
            try:
                citations_value = json.loads(relationship.get("citations") or "[]")
            except (json.JSONDecodeError, TypeError):
                citations_value = []
            if isinstance(citations_value, list):
                relation_citations.extend(
                    item for item in citations_value if isinstance(item, dict)
                )
        details.extend(f"Evidence: {item}" for item in dict.fromkeys(relation_evidence))
        try:
            pages = json.loads(row.get("page_numbers") or "[]")
        except json.JSONDecodeError:
            pages = []
        try:
            citations = json.loads(row.get("citations") or "[]")
        except json.JSONDecodeError:
            citations = []
        page = next(
            (
                item.get("processed_page_number")
                for item in relation_citations
                if type(item.get("processed_page_number")) is int
                and item["processed_page_number"] > 0
                and (
                    page_range is None
                    or page_range[0] <= item["processed_page_number"] <= page_range[1]
                )
            ),
            None,
        )
        if not page and isinstance(pages, list):
            page = next(
                (
                    item
                    for item in pages
                    if type(item) is int
                    and item > 0
                    and (page_range is None or page_range[0] <= item <= page_range[1])
                ),
                None,
            )
        quote = next(
            (
                str(item.get("quote"))
                for item in relation_citations
                if item.get("quote")
            ),
            "",
        )
        if not quote and isinstance(citations, list):
            quote = next(
                (
                    str(item.get("quote"))
                    for item in citations
                    if isinstance(item, dict) and item.get("quote")
                ),
                "",
            )
        citation = {
            "title": str(row.get("name") or "Book graph evidence"),
            "url": "",
            "book_id": book_id,
            "page": page,
            "chapter": "",
            "section": "book graph",
            "snippet": quote[: params.MAX_EVIDENCE_CHARS],
            "source": "neo4j_graph",
        }
        evidence.append(
            {
                "id": f"neo4j:{row.get('id')}",
                "text": "\n".join(part for part in details if part)[
                    : params.MAX_EVIDENCE_CHARS
                ],
                "score": float(row.get("matched_terms") or 0),
                "source": "neo4j_graph",
                "citation": citation,
            }
        )
    return evidence


async def retrieve_source(
    source: str,
    book_id: str,
    query: str,
    index: dict[str, Any],
    top_k: int = params.TOP_K,
    neo4j_intent: schemas.Neo4jQueryIntent | None = None,
    page_range: tuple[int, int] | None = None,
) -> list[dict[str, Any]]:
    """Query one local store using the supplied immutable index snapshot."""
    if source == "elasticsearch":
        return await _retrieve_ingestion_full_text(
            book_id, query, index, top_k, page_range
        )
    if source == "qdrant":
        return await _retrieve_ingestion_vectors(
            book_id, query, index, top_k, page_range
        )
    if source == "neo4j":
        return await _retrieve_ingestion_graph(
            book_id,
            query,
            index,
            min(top_k, params.GRAPH_TOP_K),
            neo4j_intent,
            page_range,
        )
    raise ValueError(f"Unsupported BD retrieval source: {source}")
