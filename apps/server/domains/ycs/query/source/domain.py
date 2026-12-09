"""Pure projection, validation, and schema-contract helpers for YCS Query.

Store calls and orchestration live in `source/indexes/` and `source/service.py`.
These helpers define the YCS query contract and normalize store responses."""

from __future__ import annotations
import infra
from . import entities, errors, params, patterns
from ... import ingestion


import hashlib
import json
from re import Match
from typing import Any


def schema_fingerprint(schema: dict[str, Any]) -> str:
    """Return a stable identifier for a backend schema snapshot."""
    encoded = json.dumps(
        schema,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _snippet(text: str | None) -> str:
    """Cap free-text fields so a single hit can't bloat the response."""
    if not text:
        return ""
    text = str(text).strip()
    if len(text) <= params.SNIPPET_CHARS:
        return text
    return text[: params.SNIPPET_CHARS].rstrip() + "…"


# Elasticsearch — YCS metadata + canonical transcriptions. Elasticsearch
# returns the physical index name for alias searches, so normalize it
# before routing hits or exposing the index name to callers.


def project_es_hit(hit: dict[str, Any], app: str = params.APP_YCS) -> dict[str, Any]:
    """ES `{_index, _id, _score, _source}` → `QueryHit` dict.

    Two-index branching: the metadata index carries the human-friendly
    `title` + `webpage_url`; the transcriptions index carries the
    `content` + a `video_id` foreign key. Title falls back to the
    video_id so transcript hits don't render with an empty title."""
    src = hit.get("_source", {}) or {}
    physical_index = hit.get("_index", "")
    index = infra.elasticsearch.keys.ALIAS_BY_PHYSICAL_INDEX.get(
        physical_index,
        physical_index,
    )
    hit_id = str(hit.get("_id", ""))
    score = hit.get("_score")

    if index == infra.elasticsearch.keys.INDEX_TRANSCRIPTIONS:
        video_id = src.get("video_id") or hit_id.split("_")[0]
        title = f"Transcript · {video_id} ({src.get('lang') or 'n/a'})"
        snippet = _snippet(src.get("content"))
        url = f"https://www.youtube.com/watch?v={video_id}" if video_id else ""
    else:
        # Metadata index (or any future index that follows its shape).
        title = src.get("title") or hit_id
        snippet = _snippet(src.get("description"))
        url = src.get("webpage_url") or ""

    return {
        "kind": params.BACKEND_ES,
        "app": app,
        "id": hit_id,
        "title": title,
        "snippet": snippet,
        "score": float(score) if isinstance(score, (int, float)) else None,
        "url": url,
        "extra": {
            "index": index,
            "_source": src,
        },
    }


# Qdrant — YCS (`coelhonexus-ycs-ingestion` alias).
def project_qdrant_point(point: Any, app: str) -> dict[str, Any]:
    """Qdrant point (ScoredPoint or Record) → `QueryHit` dict.

    YCS payload: `content / video_id / title / channel / webpage_url`."""
    payload = (
        (getattr(point, "payload", None) or {})
        if not isinstance(point, dict)
        else point.get("payload", {})
    )
    pid = str(
        getattr(point, "id", "") if not isinstance(point, dict) else point.get("id", "")
    )
    score = (
        getattr(point, "score", None)
        if not isinstance(point, dict)
        else point.get("score")
    )

    # YCS — coelhonexus-ycs-ingestion collection alias
    video_id = payload.get("video_id") or ""
    chunk = payload.get("chunk_index")
    title = payload.get("title") or video_id
    if chunk is not None and video_id:
        title = f"{title}  · chunk {chunk}"
    snippet = _snippet(payload.get("content"))
    url = payload.get("webpage_url") or (
        f"https://www.youtube.com/watch?v={video_id}" if video_id else ""
    )

    return {
        "kind": params.BACKEND_QDRANT,
        "app": app,
        "id": pid,
        "title": title,
        "snippet": snippet,
        "score": float(score) if isinstance(score, (int, float)) else None,
        "url": url,
        "extra": {"payload": payload},
    }


# Neo4j — YCS (Document/Video/Channel/__Entity__). The Cypher in `service.py`
# returns a uniform projection dict; the helper below just re-shapes it into
# a QueryHit.
def project_neo4j_row(row: dict[str, Any], app: str) -> dict[str, Any]:
    """Cypher row → `QueryHit`.

    Expected row shape (built by service-side Cypher):
      `{label, key, title, snippet, url, properties}`."""
    label = row.get("label") or ""
    key = str(row.get("key") or "")
    title = row.get("title") or key
    snippet = _snippet(row.get("snippet"))
    url = row.get("url") or ""
    properties = row.get("properties") or {}

    return {
        "kind": params.BACKEND_NEO4J,
        "app": app,
        "id": f"{label}:{key}" if label else key,
        "title": title,
        "snippet": snippet,
        "score": None,
        "url": url,
        "extra": {
            "label": label,
            "properties": properties,
        },
    }


# Two-layer schema declared floor (structural contract) — the "floor" of
# the two-layer schema (live + declared) the AI prompt grounds on. Why we
# need a declared floor:
#
#   · ES   — mappings come back from `GET _mapping` even on an empty
#            index, so the floor is mostly redundant there. But if the
#            cluster is briefly unreachable we still want the AI to
#            know the field shapes.
#   · Qdrant — `get_collection` returns the declared payload-index
#            keys, but the FULL payload shape (unindexed fields like
#            `content`, `chunk_index`) is only observable via `scroll`.
#            Empty collection → no observable keys → AI flies blind.
#   · Neo4j — `db.labels()` / `db.relationshipTypes()` / `db.schema.*`
#            only return what EXISTS. An empty graph returns nothing.
#            Without a declared floor the AI has no shape to ground on
#            at day-zero.
#
# Sources of truth (so the declared schema stays in sync with what
# gets WRITTEN to each store):
#
#   ES     → infra/elasticsearch/schemas.py  (METADATA_MAPPING,
#                                               TRANSCRIPTIONS_MAPPING)
#   Qdrant → domains.ycs.ingestion.source.indexes.qdrant_index.domain     (build_payload — the
#                                               writer's payload shape)
#   Neo4j  → domains/ycs/rag/source/indexes/neo4j_index/* + entity-merger Cypher
#            (build_video_metadata_graph creates Video+Channel+BELONGS_TO;
#             Docling Graph creates __Entity__ + Document with
#             the .video_id tag).
#
# Update these functions when the writer shape changes.


def declared_es_schema() -> dict[str, Any]:
    """Pull the canonical mappings out of `infra/elasticsearch/schemas.py`
    so we never drift from what `ensure_indexes()` actually creates."""
    return {
        "indices": {
            infra.elasticsearch.keys.INDEX_METADATA: {
                "mappings": infra.elasticsearch.schemas.METADATA_MAPPING["mappings"],
                "doc_count": 0,
                "samples": [],
                "field_values": {},
            },
            infra.elasticsearch.keys.INDEX_TRANSCRIPTIONS: {
                "mappings": infra.elasticsearch.schemas.TRANSCRIPTIONS_MAPPING[
                    "mappings"
                ],
                "doc_count": 0,
                "samples": [],
                "field_values": {},
            },
        },
    }


def declared_qdrant_schema() -> dict[str, Any]:
    """YCS Qdrant collection — vectors are NAMED (`dense` + `sparse`)
    so the AI knows to use `("dense", vector)` tuples on raw search.
    Payload shape from `build_payload` (the writer in
    `domains.ycs.ingestion.source.indexes.qdrant_index.domain`).

    `text_indexed_fields` is empty because the YCS ingestion bootstrap
    only creates KEYWORD indexes on `channel_id` + `video_id`. Without
    a TEXT index, Qdrant's `match: {text: ...}` operator fails at the
    Pydantic layer ("Extra inputs not permitted"). The prompt
    renderer surfaces this so the LLM stops generating bogus
    `match_text` / `match: {text: ...}` filters."""
    return {
        "collections": [
            {
                "name": ingestion.source.indexes.qdrant_index.params.QDRANT_COLLECTION,
                "points_count": 0,
                "vectors_config": {
                    "dense": {"size": 2048, "distance": "Cosine"},
                    "sparse": {"distance": "BM25 (sparse)"},
                },
                "payload_schema": {
                    # `channel_id` + `video_id` are the indexed keys
                    # ingestion sets up at bootstrap; everything else is
                    # in the payload but unindexed.
                    "channel_id": {"data_type": "keyword"},
                    "video_id": {"data_type": "keyword"},
                },
                "observed_payload_keys": list(params.QDRANT_EXPECTED_PAYLOAD_KEYS),
                # Fields with a TEXT payload index — required for
                # `match: {text: ...}`. YCS ingestion creates none today;
                # for full-text search on transcripts the user should
                # switch to the Elasticsearch backend.
                "text_indexed_fields": [],
                "samples": [],
            }
        ],
    }


def declared_neo4j_schema() -> dict[str, Any]:
    """YCS graph shape — what the writers actually create:

      · Docling Graph        → (:__Entity__) + (:Document) +
                               (Document)-[:MENTIONS]->(__Entity__)
      · build_video_metadata_graph → (:Video) + (:Channel) +
                               (Video)-[:BELONGS_TO]->(Channel)

    Property names confirmed by reading the YCS Neo4j index service.
    (lines 804-823) + the retriever's Cypher (`retriever/neo4j.py`)."""
    return {
        "labels": ["YCS", "__Entity__", "Document", "Video", "Channel"],
        "relationship_types": ["MENTIONS", "BELONGS_TO"],
        "node_properties": {
            "Video": [
                {"name": "id", "types": ["String"]},
                {"name": "title", "types": ["String"]},
                {"name": "channel_id", "types": ["String"]},
                {"name": "upload_date", "types": ["String"]},
                {"name": "webpage_url", "types": ["String"]},
            ],
            "Channel": [
                {"name": "id", "types": ["String"]},
                {"name": "name", "types": ["String"]},
            ],
            "Document": [
                # LangChain's GraphDocument writer keeps the doc's
                # `text` and our YCS code stamps `.video_id`
                # explicitly so re-ingest can skip processed videos.
                {"name": "video_id", "types": ["String"]},
                {"name": "text", "types": ["String"]},
            ],
            "__Entity__": [
                {"name": "id", "types": ["String"]},
                {"name": "description", "types": ["String"]},
            ],
        },
        # Declared relationships — `count=None` flag = "we know this
        # pattern exists in the writer code; we just don't know how
        # many instances are live". Live discovery fills in the
        # count + may add patterns the writer didn't predict (e.g.
        # the graph extractor creates inter-entity rels with
        # type names derived from the LLM's output).
        "relationship_patterns": [
            {
                "src": "Document",
                "rel": "MENTIONS",
                "dst": "__Entity__",
                "count": None,
                "declared": True,
            },
            {
                "src": "Video",
                "rel": "BELONGS_TO",
                "dst": "Channel",
                "count": None,
                "declared": True,
            },
        ],
        "node_samples": {},
    }


# Raw-DSL read-only safety guards. Each helper takes a raw user payload
# and either returns it (passes) or raises `errors.QueryNotAllowed` with
# a human-readable reason. The router maps that exception to HTTP 400 so
# the editor can show the message inline.
#
# Patterns are conservative — false positives (refuse a benign query)
# are preferred to false negatives (allow a write through). When in
# doubt, refuse.


def _strip_cypher_strings(query: str) -> str:
    return patterns.CYPHER_STRING.sub(" ", query)


def _cypher_paren_end(query: str, start: int) -> int | None:
    depth = 0
    for index in range(start, len(query)):
        if query[index] == "(":
            depth += 1
        elif query[index] == ")":
            depth -= 1
            if depth == 0:
                return index
    return None


def _node_has_scope_label(node_pattern: str) -> bool:
    brace_depth = 0
    bracket_depth = 0
    paren_depth = 0
    index = 0
    while index < len(node_pattern):
        char = node_pattern[index]
        if char == "{":
            brace_depth += 1
        elif char == "}":
            brace_depth = max(0, brace_depth - 1)
        elif char == "[":
            bracket_depth += 1
        elif char == "]":
            bracket_depth = max(0, bracket_depth - 1)
        elif char == "(":
            paren_depth += 1
        elif char == ")":
            paren_depth = max(0, paren_depth - 1)
        elif char == ":" and not (brace_depth or bracket_depth or paren_depth):
            label_start = index + 1
            while (
                label_start < len(node_pattern) and node_pattern[label_start].isspace()
            ):
                label_start += 1
            if label_start < len(node_pattern) and node_pattern[label_start] == "`":
                label_end = node_pattern.find("`", label_start + 1)
                label = (
                    node_pattern[label_start + 1 : label_end] if label_end >= 0 else ""
                )
            else:
                label_match = patterns.CYPHER_LABEL_IDENTIFIER.match(
                    node_pattern, label_start
                )
                label = label_match.group(0) if label_match else ""
            if label == params.NEO4J_SCOPE_LABEL:
                return True
        index += 1
    return False


def _cypher_match_end(query: str, start: int) -> int:
    depths = {"(": 0, "[": 0, "{": 0}
    closing = {")": "(", "]": "[", "}": "{"}
    for index in range(start, len(query)):
        if not any(depths.values()) and patterns.CYPHER_CLAUSE_BOUNDARY.match(
            query, index
        ):
            return index
        char = query[index]
        if char in depths:
            depths[char] += 1
        elif char in closing:
            opener = closing[char]
            depths[opener] = max(0, depths[opener] - 1)
    return len(query)


def _cypher_match_has_scoped_nodes(query: str) -> tuple[bool, bool, bool]:
    match_found = False
    node_found = False
    every_node_scoped = True
    for clause in patterns.CYPHER_MATCH_CLAUSE.finditer(query):
        match_found = True
        start = clause.end()
        end = _cypher_match_end(query, start)
        segment = query[start:end]
        for index, char in enumerate(segment):
            if char != "(":
                continue
            prefix = segment[:index].rstrip()
            if prefix and (prefix[-1].isalnum() or prefix[-1] in "_`"):
                previous_identifier = patterns.CYPHER_IDENTIFIER.search(prefix)
                if (
                    previous_identifier
                    and previous_identifier.group(0).upper() != "MATCH"
                ):
                    continue
            close = _cypher_paren_end(segment, index)
            if close is None:
                return match_found, node_found, False
            content = segment[index + 1 : close]
            if content.lstrip().startswith("("):
                continue
            node_found = True
            if not _node_has_scope_label(content):
                every_node_scoped = False
    return match_found, node_found, every_node_scoped


def assert_cypher_ycs_scoped(query: str) -> None:
    """Require every matched node to carry the YCS app marker label."""
    scan = patterns.CYPHER_VALUE_STRING.sub(" ", query)
    scan = patterns.CYPHER_LINE_COMMENT.sub(" ", scan)
    scan = patterns.CYPHER_BLOCK_COMMENT.sub(" ", scan)
    if patterns.CYPHER_PATTERN_COMPREHENSION.search(scan):
        raise errors.QueryNotAllowed(
            "Cypher pattern comprehensions are unavailable in YCS Query; use a scoped MATCH clause."
        )
    if patterns.CYPHER_VARIABLE_LENGTH_REL.search(
        scan
    ) or patterns.CYPHER_QUANTIFIED_REL.search(scan):
        raise errors.QueryNotAllowed(
            "Variable-length relationships are unavailable in YCS Query; use the scoped relationship patterns from the schema."
        )
    match_found, node_found, every_node_scoped = _cypher_match_has_scoped_nodes(scan)
    if not match_found or not node_found:
        raise errors.QueryNotAllowed(
            f"YCS Neo4j queries must MATCH nodes with the :{params.NEO4J_SCOPE_LABEL} app label."
        )
    if not every_node_scoped:
        raise errors.QueryNotAllowed(
            f"Every Neo4j node pattern must include the :{params.NEO4J_SCOPE_LABEL} app label. "
            f"Add :{params.NEO4J_SCOPE_LABEL} to each node in MATCH and OPTIONAL MATCH, "
            "while preserving its schema labels."
        )


def assert_cypher_readonly(query: str) -> None:
    """Raise `errors.QueryNotAllowed` if the Cypher query looks like it writes.

    Implementation note — we tokenize on word boundaries + case-fold,
    then check each token against the keyword set. Easier to reason
    about than a giant alternation regex; cheap enough on Cypher-sized
    inputs (kilobytes)."""
    if not query.strip():
        raise errors.QueryNotAllowed("Empty Cypher.")

    scan = _strip_cypher_strings(query).lower()

    # Comments — strip line + block comments so a write keyword inside
    # `// CREATE ...` doesn't trigger.
    scan = patterns.CYPHER_LINE_COMMENT.sub(" ", scan)
    scan = patterns.CYPHER_BLOCK_COMMENT.sub(" ", scan)

    tokens = patterns.CYPHER_IDENTIFIER.findall(scan)
    bad = sorted({t for t in tokens if t in params.CYPHER_WRITE_KEYWORDS})
    if bad:
        raise errors.QueryNotAllowed(
            f"Cypher contains write keyword(s): {', '.join(bad)}. "
            "The Query page is read-only — use MATCH / RETURN only.",
        )
    if patterns.CYPHER_LOAD_CSV.search(scan):
        raise errors.QueryNotAllowed(
            "LOAD CSV is unavailable in the YCS Query workbench."
        )
    if patterns.CYPHER_USE_CLAUSE.search(scan):
        raise errors.QueryNotAllowed(
            "Switching Neo4j databases is unavailable in the YCS Query workbench."
        )
    if patterns.CYPHER_UNSCOPED_PATH_FN.search(scan):
        raise errors.QueryNotAllowed(
            "Existence and shortest-path pattern functions are unavailable in the YCS Query workbench."
        )
    m = patterns.CYPHER_WRITE_PROC.search(scan)
    if m:
        raise errors.QueryNotAllowed(
            f"Cypher calls a blocked write/mutation procedure ({m.group(0).strip()}).",
        )
    if patterns.CYPHER_CALL_PROCEDURE.search(scan):
        raise errors.QueryNotAllowed(
            "Cypher procedures are unavailable in the YCS Query workbench. "
            "Read-only CALL { ... } subqueries are supported when every matched node is :YCS-scoped."
        )
    limit_match = patterns.CYPHER_LIMIT_VALUE.search(scan)
    if limit_match is None:
        raise errors.QueryNotAllowed(
            "Neo4j queries must include an explicit numeric LIMIT."
        )
    assert_cypher_ycs_scoped(query)


def parse_es_body(text: str) -> entities.ParsedESBody:
    """Parse + validate an ES query body.

    Accepted shape — the JSON body you'd POST to `_search`. We DON'T
    accept the URL path here; the server pins the path to `_search` on
    the YCS indexes, so the user can only ever issue a read. The body
    is checked for:
      - valid JSON
      - top-level `query` clause (refuse free-form `script`/`update`/
        `delete_by_query` payloads if the user smuggles them in)
      - a default `size` when absent
    """
    if not text.strip():
        raise errors.QueryNotAllowed("Empty Elasticsearch body.")
    try:
        body = json.loads(text)
    except json.JSONDecodeError as e:
        raise errors.QueryNotAllowed(
            f"Invalid JSON: {e.msg} at line {e.lineno} col {e.colno}"
        )
    if not isinstance(body, dict):
        raise errors.QueryNotAllowed(
            f"Elasticsearch body must be a JSON object (got {type(body).__name__}).",
        )
    # Refuse the obvious write shapes — `delete_by_query` and
    # `update_by_query` use the same JSON body but a different URL; the
    # user might mistakenly paste a body intended for them.
    for forbidden in ("script", "scripted_metric"):
        if forbidden in body:
            raise errors.QueryNotAllowed(
                f"`{forbidden}` clauses are blocked (write surface).",
            )

    synth = False
    if "size" not in body:
        body["size"] = params.ES_DEFAULT_SIZE
        synth = True
    else:
        try:
            n = int(body["size"])
        except (TypeError, ValueError):
            raise errors.QueryNotAllowed(
                f"`size` must be an integer, got {body['size']!r}."
            )
        if n < 0:
            raise errors.QueryNotAllowed("`size` must be >= 0.")

    return entities.ParsedESBody(body=body, synth_size=synth)


def parse_qdrant_body(text: str) -> entities.ParsedQdrantOp:
    """Accept a Qdrant body shaped as:

        { "op": "search" | "scroll" | "query_points" | "count",
          ... body for that op ... }

    The `op` discriminator picks which client method we call; the
    remainder is forwarded as kwargs. Only read ops are listed in
    `params.QDRANT_READ_OPS`, so writes (`upsert`, `delete`, `update`) are
    rejected by virtue of not being in the set."""
    if not text.strip():
        raise errors.QueryNotAllowed("Empty Qdrant body.")
    try:
        body = json.loads(text)
    except json.JSONDecodeError as e:
        raise errors.QueryNotAllowed(
            f"Invalid JSON: {e.msg} at line {e.lineno} col {e.colno}"
        )
    if not isinstance(body, dict):
        raise errors.QueryNotAllowed(
            f"Qdrant body must be a JSON object (got {type(body).__name__}).",
        )
    op = body.get("op", "search")
    if op not in params.QDRANT_READ_OPS:
        raise errors.QueryNotAllowed(
            f"Qdrant op {op!r} is not allowed. "
            f"Read-only ops: {', '.join(params.QDRANT_READ_OPS)}.",
        )

    filter_argument = {
        "search": "query_filter",
        "query_points": "query_filter",
        "scroll": "scroll_filter",
        "count": "count_filter",
    }.get(op)
    if "filter" in body and filter_argument in body:
        raise errors.QueryNotAllowed(
            f"Use either `filter` or `{filter_argument}`, not both.",
        )
    if "query_vector" in body and "query" in body:
        raise errors.QueryNotAllowed("Use `query` or `query_vector`, not both.")

    if "query_text" in body:
        query_text = body["query_text"]
        if op not in {"search", "query_points"}:
            raise errors.QueryNotAllowed(
                "`query_text` is only supported by Qdrant search operations.",
            )
        if not isinstance(query_text, str) or not query_text.strip():
            raise errors.QueryNotAllowed(
                "`query_text` must contain natural-language search text."
            )
        if len(query_text) > params.MAX_QDRANT_QUERY_TEXT_CHARS:
            raise errors.QueryNotAllowed(
                f"`query_text` exceeds {params.MAX_QDRANT_QUERY_TEXT_CHARS} characters.",
            )
        if "query_vector" in body or "query" in body:
            raise errors.QueryNotAllowed(
                "Use `query_text` or a vector query, not both."
            )

    # Validate `limit` for point-returning operations, and preserve the
    # default when the caller omits it.
    if op in ("search", "scroll", "query_points"):
        limit = body.get("limit", params.QDRANT_DEFAULT_LIMIT)
        try:
            n = int(limit)
        except (TypeError, ValueError):
            raise errors.QueryNotAllowed(f"`limit` must be an integer, got {limit!r}.")
        if n < 1:
            raise errors.QueryNotAllowed("`limit` must be >= 1.")
        body["limit"] = n

    return entities.ParsedQdrantOp(op=op, body=body)


def check_with_safety(text: str, *, backend: str) -> tuple[bool, str | None]:
    """Apply the same safety guards the Run path uses — so the AI
    output passes the EXACT same gate as user-typed content. Returns
    `(ok, error)`."""
    try:
        if backend == params.BACKEND_NEO4J:
            assert_cypher_readonly(text)
        elif backend == params.BACKEND_ES:
            parse_es_body(text)
        elif backend == params.BACKEND_QDRANT:
            parse_qdrant_body(text)
    except errors.QueryNotAllowed as e:
        return False, str(e)
    except Exception as e:  # noqa: BLE001
        return False, f"{type(e).__name__}: {e}"
    return True, None


# Pure response-shape helpers (Functional Core half of `service.py`'s
# query/raw-query orchestration).


def unsupported_response(backend: str, app: str, q: str) -> dict[str, Any]:
    """Same shape as a real response — `supported=False` is the only
    signal the UI needs to render the "no data here" state. Returns a
    kwargs dict for `schemas.QueryResponse(**...)` rather than the
    schema instance itself, so this stays free of the schemas import
    for callers that only want the raw shape."""
    return {
        "backend": backend,
        "app": app,
        "supported": False,
        "namespace": "",
        "q": q,
        "hits": [],
    }


def raw_disallowed_response(backend: str, app: str, msg: str) -> dict[str, Any]:
    """Validation rejection kwargs for `schemas.RawQueryResponse(**...)` —
    `ok=False` so the editor's error band lights up."""
    return {
        "backend": backend,
        "app": app,
        "ok": False,
        "error": msg,
    }


def raw_execution_summary(result: dict[str, Any]) -> dict[str, Any]:
    """Keep only bounded execution metadata for query history."""
    duration = result.get("took_ms")
    total = result.get("total")
    hits = result.get("hits")
    error = result.get("error")
    summary: dict[str, Any] = {
        "status": "succeeded" if result.get("ok") is True else "failed",
        "duration_ms": min(
            params.MAX_HISTORY_DURATION_MS,
            max(0, int(duration)) if isinstance(duration, (int, float)) else 0,
        ),
        "returned_count": len(hits) if isinstance(hits, list) else 0,
    }
    if isinstance(total, int) and not isinstance(total, bool):
        summary["result_count"] = max(0, total)
    if result.get("ok") is not True and isinstance(error, str) and error.strip():
        summary["error"] = error.strip()[: params.MAX_HISTORY_ERROR_CHARS]
    return summary


def translate_qdrant_body(body: dict[str, Any], operation: str) -> dict[str, Any]:
    """Translate Query-page aliases to the installed Qdrant client kwargs.

    The editor accepts REST-style `filter`, while the Python client names
    that argument per operation. Legacy `query_vector` is translated to
    `query` for search operations."""
    out = dict(body)
    filter_argument = {
        "search": "query_filter",
        "query_points": "query_filter",
        "scroll": "scroll_filter",
        "count": "count_filter",
    }.get(operation)
    if "filter" in out and filter_argument:
        out[filter_argument] = out.pop("filter")

    if operation in {"search", "query_points"} and "query_vector" in out:
        qv = out.pop("query_vector")
        query, using = qv, None
        if isinstance(qv, dict) and "name" in qv and "vector" in qv:
            using, query = qv["name"], qv["vector"]
        elif (
            isinstance(qv, list)
            and len(qv) == 2
            and isinstance(qv[0], str)
            and isinstance(qv[1], list)
        ):
            using, query = qv
        out["query"] = query
        if using is not None:
            out["using"] = using
    return out


def translate_search_body(body: dict[str, Any]) -> dict[str, Any]:
    """Compatibility wrapper for legacy search-body callers."""
    return translate_qdrant_body(body, "search")


def _extract_balanced_json(s: str) -> str:
    """Walk from the first `{` to its matching `}`, ignoring braces
    inside string literals (handles escaped quotes). Returns the
    enclosed JSON or `s` unchanged if no balanced object is found —
    cheap defense against prose around the JSON body."""
    start = s.find("{")
    if start < 0:
        return s
    depth = 0
    in_str = False
    esc = False
    for i, ch in enumerate(s[start:], start=start):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return s[start : i + 1]
    return s


def extract_cypher(s: str) -> str:
    """Pull just the Cypher out of a response that may also contain
    prose, fenced blocks, or other commentary.

    Real-world failure mode (2026-06-16, "best graph about Brasil"):
    the LLM wrote prose around the Cypher — e.g. "I'll create a query
    that…" / "this will delete duplicates from the result". The prose
    contained `create` / `delete`, which the safety regex flagged as
    write ops, rejecting an otherwise-valid READ-only query.

    Extraction strategy (each step strictly stronger than the last):
      1. Fenced block ANYWHERE — triple-backtick blocks, optionally
         tagged ``cypher`` / ``cql``. Strong signal; almost never
         matches inside natural prose.
      2. Per-LINE scan for a line that STARTS with a Cypher clause
         pattern (MATCH `(`, OPTIONAL MATCH `(`, CALL foo.bar`(`, or
         WITH/UNWIND/RETURN + identifier). The next-token requirement
         filters out prose words like "match the entity then …".
      3. Last-resort: substring search for `MATCH (` or `OPTIONAL
         MATCH (` with the opening paren mandatory — that's about as
         strong a Cypher signal as you can get in a single token.
      4. Failing all three, return the input verbatim and let the
         safety regex deliver a precise rejection message."""
    if not s:
        return s
    # 1. Fenced extraction.
    fence = patterns.CYPHER_FENCE.search(s)
    if fence:
        return fence.group(1).strip()
    # 2. Per-line scan for the FIRST line that opens a Cypher clause.
    #    The next-token after the keyword (`(` or `\S`) is what
    #    distinguishes "MATCH (x)" from a prose word like "match".
    lines = s.split("\n")
    for i, line in enumerate(lines):
        if patterns.CYPHER_LINE_START.match(line):
            return "\n".join(lines[i:]).strip()
    # 3. Substring fallback — only the strongest signals (`KEYWORD (`)
    #    to avoid grabbing prose words.
    m = patterns.CYPHER_QUERY_START.search(s)
    if m:
        return s[m.start() :].strip()
    # 4. Give up — let safety speak.
    return s


def _format_cypher(s: str) -> str:
    """Cypher polish — inject newlines before major clause keywords so
    a single-line model response renders multi-line + legible.

    Pipeline:
      1. Normalize line endings + strip.
      2. PROTECT string literals + `//` + `/* */` comments by swapping
         them out for placeholders — so we never insert newlines inside
         a quoted token (e.g. `RETURN \"what to RETURN\"` shouldn't
         break in the middle of the string).
      3. Inject a newline before each major Cypher keyword that's
         preceded by inline whitespace. Compound keywords first
         (`OPTIONAL MATCH`, `UNION ALL`, `ORDER BY`) so they win over
         the bare single-word variants.
      4. Restore the protected literals.
      5. rstrip per line + collapse blank-line runs of 3+.

    Case-preserving: the matched keyword text is reused verbatim in the
    replacement (the LLM might output lowercase Cypher; we don't
    silently upper-case it)."""
    if not s.strip():
        return ""
    src = s.replace("\r\n", "\n").strip()

    # 1. Protect strings + comments.
    placeholders: list[str] = []

    def _protect(match: Match[str]) -> str:
        placeholders.append(match.group(0))
        return f"\x00P{len(placeholders) - 1}\x00"

    protected = patterns.CYPHER_FORMAT_PROTECTED_SPAN.sub(_protect, src)

    # 2. Split clauses using the pre-compiled pattern in patterns.py.
    protected = patterns.CYPHER_FORMAT_CLAUSE.sub(
        lambda match: "\n" + match.group(1),
        protected,
    )

    # 3. Restore protected spans.
    out = patterns.CYPHER_PLACEHOLDER.sub(
        lambda match: placeholders[int(match.group(1))],
        protected,
    )

    # 4. Final normalization.
    out = "\n".join(line.rstrip() for line in out.split("\n"))
    out = patterns.CYPHER_BLANK_LINES.sub("\n\n", out)
    return out.strip()


def post_clean(text: str, *, backend: str) -> str:
    """Strip markdown fences + leading/trailing prose the model sometimes
    can't help adding, then PRETTY-FORMAT the result so the editor
    shows it indented + readable.

      - JSON backends → balance braces to extract the JSON object,
        then `json.loads` + `json.dumps(indent=2)` so the final body
        is canonical-pretty (2-space indent, stable key order, no
        trailing whitespace). Falls back to the raw extract if the
        text doesn't parse — that path also gets surfaced by the
        safety guard and triggers a self-repair retry.
      - Cypher → rstrip per line, collapse blank-line runs > 2,
        and strip leading/trailing whitespace. The few-shot
        exemplars already teach the LLM the line-per-clause style;
        we just polish what came back.
    """
    if not text:
        return ""
    s = text.strip()

    if s.startswith("```"):
        s = s.split("\n", 1)[1] if "\n" in s else s
    if s.endswith("```"):
        s = s.rsplit("```", 1)[0]
    s = s.strip()

    if backend in (params.BACKEND_ES, params.BACKEND_QDRANT):
        extracted = _extract_balanced_json(s)
        try:
            obj = json.loads(extracted)
        except json.JSONDecodeError:
            # Common LLM mistake: trailing commas before `}` / `]`.
            # Standard JSON forbids them; one permissive sweep recovers
            # the most frequent failure mode without pulling in json5.
            relaxed = patterns.JSON_TRAILING_COMMA.sub(r"\1", extracted)
            try:
                obj = json.loads(relaxed)
            except json.JSONDecodeError:
                # Truly malformed — return raw so the safety guard
                # surfaces a precise error and self-repair fires.
                return extracted
        # ensure_ascii=False so unicode survives the round-trip;
        # indent=2 matches the scaffold templates in editor.js so the
        # editor renders cleanly after replacement.
        return json.dumps(obj, indent=2, ensure_ascii=False)

    if backend == params.BACKEND_NEO4J:
        return _format_cypher(extract_cypher(s))

    return s


def merge_es_schema(declared: dict[str, Any], live: dict[str, Any]) -> dict[str, Any]:
    """Per-index overlay. Declared mappings are kept ONLY when live is
    missing/erroring (live wins on mappings to track schema drift);
    samples + field_values + doc_count come from live."""
    out: dict[str, Any] = {"indices": {}}
    for name, idx in (declared.get("indices") or {}).items():
        out["indices"][name] = dict(idx)
    for name, idx in (live.get("indices") or {}).items():
        cur = out["indices"].get(name, {})
        if idx.get("error"):
            # Live had an error for this index — keep declared floor
            cur["error"] = idx["error"]
            out["indices"][name] = cur
            continue
        if idx.get("mappings"):
            cur["mappings"] = idx["mappings"]
        cur["doc_count"] = idx.get("doc_count", cur.get("doc_count", 0))
        cur["samples"] = idx.get("samples") or cur.get("samples", [])
        cur["field_values"] = idx.get("field_values") or cur.get("field_values", {})
        out["indices"][name] = cur
    return out


def merge_qdrant_schema(
    declared: dict[str, Any], live: dict[str, Any]
) -> dict[str, Any]:
    """Per-collection overlay. Declared payload-key list is the floor
    (union with whatever the live scroll observed). Live vectors_config
    + samples + points_count overlay. `text_indexed_fields` is derived
    from the declared payload_schema where data_type == 'text'; live
    can add to it if a field has a text index in production that the
    declared floor doesn't list."""
    declared_cols = {c["name"]: c for c in (declared.get("collections") or [])}
    live_cols = {c["name"]: c for c in (live.get("collections") or [])}
    out_cols: list[dict[str, Any]] = []
    for name in set(declared_cols) | set(live_cols):
        d = declared_cols.get(name, {})
        l = live_cols.get(name, {})
        if l.get("error"):
            merged = dict(d)
            merged["error"] = l["error"]
            out_cols.append(merged)
            continue
        text_idx: set[str] = set(d.get("text_indexed_fields") or [])
        text_idx.update(l.get("text_indexed_fields") or [])
        for field, cfg in (l.get("payload_schema") or {}).items():
            dt = str((cfg or {}).get("data_type") or "").lower()
            if dt.startswith("text"):
                text_idx.add(field)
        merged = {
            "name": name,
            "points_count": l.get("points_count", d.get("points_count", 0)),
            "vectors_config": l.get("vectors_config") or d.get("vectors_config"),
            "payload_schema": l.get("payload_schema") or d.get("payload_schema") or {},
            "observed_payload_keys": sorted(
                set(d.get("observed_payload_keys") or [])
                | set(l.get("observed_payload_keys") or [])
            ),
            "text_indexed_fields": sorted(text_idx),
            "samples": l.get("samples") or d.get("samples") or [],
        }
        out_cols.append(merged)
    return {"collections": out_cols}


def merge_neo4j_schema(
    declared: dict[str, Any], live: dict[str, Any]
) -> dict[str, Any]:
    """Union of labels + rel types; union of properties per label; merge
    of relationship_patterns marking declared-but-unobserved with
    `count=null`, declared-AND-observed with the live count, and
    live-only (LLM-invented inter-entity rels) untouched."""
    if live.get("error") and not (live.get("labels") or live.get("relationship_types")):
        # Live call totally failed — pass declared with the error annotated.
        out = dict(declared)
        out["error"] = live["error"]
        return out

    labels = sorted(set(declared.get("labels") or []) | set(live.get("labels") or []))
    rels = sorted(
        set(declared.get("relationship_types") or [])
        | set(live.get("relationship_types") or [])
    )

    node_props: dict[str, list[dict[str, Any]]] = {}
    for source in (
        declared.get("node_properties") or {},
        live.get("node_properties") or {},
    ):
        for label, props in source.items():
            current = {p["name"]: p for p in node_props.get(label, [])}
            for p in props or []:
                # live overrides declared on property types (schema drift is real)
                current[p["name"]] = p
            node_props[label] = list(current.values())

    # Live count takes precedence; declared-only entries keep count=None to signal structurally valid but empty.
    pat: dict[tuple[str, str, str], dict[str, Any]] = {}
    for p in declared.get("relationship_patterns") or []:
        key = (p.get("src", ""), p.get("rel", ""), p.get("dst", ""))
        pat[key] = {**p, "declared": True}
    for p in live.get("relationship_patterns") or []:
        key = (p.get("src", ""), p.get("rel", ""), p.get("dst", ""))
        if key in pat:
            pat[key] = {**pat[key], "count": p.get("count"), "observed": True}
        else:
            pat[key] = {**p, "observed": True}

    def _pat_sort(p: dict[str, Any]):
        c = p.get("count")
        return (-(c if c is not None else -1), p.get("src", ""), p.get("rel", ""))

    rel_patterns = sorted(pat.values(), key=_pat_sort)

    node_samples: dict[str, list[dict[str, Any]]] = {}
    for source in (declared.get("node_samples") or {}, live.get("node_samples") or {}):
        for label, samples in source.items():
            if samples:
                node_samples[label] = samples
            elif label not in node_samples:
                node_samples[label] = []

    out: dict[str, Any] = {
        "labels": labels,
        "relationship_types": rels,
        "node_properties": node_props,
        "relationship_patterns": rel_patterns,
        "node_samples": node_samples,
    }
    if live.get("error"):
        out["error"] = live["error"]
    return out


def truncate_doc(src: dict, *, max_field_chars: int = 240) -> dict:
    """Trim long string fields in a sample `_source` so the prompt
    stays under-budget. Lists are shallow-truncated to 3 items."""
    out: dict[str, Any] = {}
    for k, v in (src or {}).items():
        if isinstance(v, str):
            out[k] = v if len(v) <= max_field_chars else v[:max_field_chars] + "…"
        elif isinstance(v, list):
            out[k] = v[:3]
        elif isinstance(v, dict):
            out[k] = {ik: iv for ik, iv in list(v.items())[:6]}
        elif isinstance(v, (int, float, bool)) or v is None:
            out[k] = v
        else:
            out[k] = str(v)
    return out


def neo4j_value(v, *, Node, Rel, Path):
    if v is None or isinstance(v, (str, int, float, bool)):
        return v
    if isinstance(v, Node):
        return {
            "_kind": "node",
            "id": v.element_id,
            "labels": list(v.labels),
            "properties": {
                k: neo4j_value(x, Node=Node, Rel=Rel, Path=Path)
                for k, x in dict(v).items()
            },
        }
    if isinstance(v, Rel):
        return {
            "_kind": "relationship",
            "id": v.element_id,
            "type": v.type,
            "start": v.start_node.element_id if v.start_node else None,
            "end": v.end_node.element_id if v.end_node else None,
            "properties": {
                k: neo4j_value(x, Node=Node, Rel=Rel, Path=Path)
                for k, x in dict(v).items()
            },
        }
    if isinstance(v, Path):
        return {
            "_kind": "path",
            "nodes": [neo4j_value(n, Node=Node, Rel=Rel, Path=Path) for n in v.nodes],
            "rels": [
                neo4j_value(r, Node=Node, Rel=Rel, Path=Path) for r in v.relationships
            ],
        }
    if isinstance(v, (list, tuple)):
        return [neo4j_value(x, Node=Node, Rel=Rel, Path=Path) for x in v]
    if isinstance(v, dict):
        return {k: neo4j_value(x, Node=Node, Rel=Rel, Path=Path) for k, x in v.items()}
    return str(v)


def neo4j_jsonify(row: dict) -> dict:
    """Neo4j driver returns Node / Relationship objects that aren't
    directly JSON-serializable. Convert each row into a plain `dict` of
    primitives preserving the graph-shape under `_node` / `_relationship`
    keys so the frontend can build a Cytoscape graph view from them."""
    out: dict = {}
    for k, v in row.items():
        out[k] = neo4j_value(
            v,
            Node=infra.neo4j.service.Node,
            Rel=infra.neo4j.service.Relationship,
            Path=infra.neo4j.service.Path,
        )
    return out


def is_supported(app: str, backend: str) -> bool:
    """True when the (app, backend) pair has data we can query."""
    return (
        params.APP_BACKENDS.get(app, {})
        .get(backend, entities.AppNamespace(False))
        .available
    )


def namespace_label(app: str, backend: str) -> str:
    """Human-readable label for the (app, backend) target — used in the
    response's `namespace` field. Empty when unsupported."""
    return (
        params.APP_BACKENDS.get(app, {})
        .get(backend, entities.AppNamespace(False))
        .label
    )
