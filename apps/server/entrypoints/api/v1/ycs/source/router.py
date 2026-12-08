"""YCS source discovery and library routes."""

from __future__ import annotations
import domains, infra
from . import domain, service

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel


router = APIRouter()


@router.post(
    "/search", response_model=domains.ycs.source.source.content.schemas.SearchResponse
)
async def search_videos(
    payload: domains.ycs.source.source.content.schemas.SearchRequest,
) -> domains.ycs.source.source.content.schemas.SearchResponse:
    """Synchronous yt-dlp `ytsearch*` — returns snippets, no persistence."""
    svc = domains.ycs.source.source.content.service.get_search_service()
    try:
        return await svc.search(payload)
    except domains.ycs.source.source.content.errors.YtDlpTimeoutError as e:
        raise HTTPException(status_code=504, detail=str(e))
    except domains.ycs.source.source.content.errors.YtDlpSubprocessError as e:
        raise HTTPException(
            status_code=502,
            detail=f"yt-dlp returncode={e.returncode}: {e.stderr[:400]}",
        )
    except domains.ycs.source.source.content.errors.YtDlpJsonParseError as e:
        raise HTTPException(
            status_code=502,
            detail=f"yt-dlp output not JSON: {e}",
        )


@router.get(
    "/videos/preview",
    response_model=domains.ycs.source.source.content.schemas.EnumerationResponse,
)
async def preview_videos(
    ids: str,
    limit: int = 100,
    offset: int = 0,
) -> domains.ycs.source.source.content.schemas.EnumerationResponse:
    """Fetch yt-dlp metadata for comma-separated IDs using the shared
    channel and playlist enumeration response shape."""
    video_ids = [v.strip() for v in (ids or "").split(",") if v.strip()]
    if not video_ids:
        raise HTTPException(
            status_code=400,
            detail="ids is required (comma-separated)",
        )
    svc = domains.ycs.source.source.content.service.get_search_service()
    try:
        return await svc.preview_videos(
            video_ids=video_ids,
            limit=limit,
            offset=offset,
        )
    except domains.ycs.source.source.content.errors.YtDlpTimeoutError as e:
        raise HTTPException(status_code=504, detail=str(e))
    except domains.ycs.source.source.content.errors.YtDlpSubprocessError as e:
        raise HTTPException(
            status_code=502,
            detail=f"yt-dlp returncode={e.returncode}: {e.stderr[:400]}",
        )
    except domains.ycs.source.source.content.errors.YtDlpJsonParseError as e:
        raise HTTPException(
            status_code=502,
            detail=f"yt-dlp output not JSON: {e}",
        )


@router.get(
    "/channel/videos",
    response_model=domains.ycs.source.source.content.schemas.EnumerationResponse,
)
async def enumerate_channel_videos(
    id: str,
    limit: int = 100,
    offset: int = 0,
) -> domains.ycs.source.source.content.schemas.EnumerationResponse:
    """Paginated channel video listing. Resolves any input shape (bare `UC…`, `@handle`, URL) to
    the uploads playlist for cheapest pagination. `total=None` when yt-dlp can't surface `playlist_count`."""
    svc = domains.ycs.source.source.content.service.get_search_service()
    try:
        return await svc.enumerate_videos(
            source="channel",
            raw_input=id,
            limit=limit,
            offset=offset,
        )
    except domains.ycs.source.source.content.errors.YtDlpTimeoutError as e:
        raise HTTPException(status_code=504, detail=str(e))
    except domains.ycs.source.source.content.errors.YtDlpSubprocessError as e:
        raise HTTPException(
            status_code=502,
            detail=f"yt-dlp returncode={e.returncode}: {e.stderr[:400]}",
        )
    except domains.ycs.source.source.content.errors.YtDlpJsonParseError as e:
        raise HTTPException(
            status_code=502,
            detail=f"yt-dlp output not JSON: {e}",
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get(
    "/playlist/videos",
    response_model=domains.ycs.source.source.content.schemas.EnumerationResponse,
)
async def enumerate_playlist_videos(
    id: str,
    limit: int = 100,
    offset: int = 0,
) -> domains.ycs.source.source.content.schemas.EnumerationResponse:
    """Paginated playlist video listing. Accepts bare `PL…`/`UU…`, full `playlist?list=…`, or `watch?v=…&list=…` URLs."""
    svc = domains.ycs.source.source.content.service.get_search_service()
    try:
        return await svc.enumerate_videos(
            source="playlist",
            raw_input=id,
            limit=limit,
            offset=offset,
        )
    except domains.ycs.source.source.content.errors.YtDlpTimeoutError as e:
        raise HTTPException(status_code=504, detail=str(e))
    except domains.ycs.source.source.content.errors.YtDlpSubprocessError as e:
        raise HTTPException(
            status_code=502,
            detail=f"yt-dlp returncode={e.returncode}: {e.stderr[:400]}",
        )
    except domains.ycs.source.source.content.errors.YtDlpJsonParseError as e:
        raise HTTPException(
            status_code=502,
            detail=f"yt-dlp output not JSON: {e}",
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/ingested-channels")
async def ingested_channels() -> dict:
    """Distinct channels in the metadata index with per-channel video count.
    Backs the Ask page's "scope to channel(s)" multi-select."""
    es = service._es()
    items = await service._terms_facet(
        es,
        facet_field="channel_id",
        label_field="channel",
    )
    return {"total": len(items), "items": items}


@router.get("/ingested-playlists")
async def ingested_playlists() -> dict:
    """Distinct playlists in the metadata index with per-playlist video
    count. Used on the Ingest page library view."""
    es = service._es()
    items = await service._terms_facet(
        es,
        facet_field="playlist_id",
        label_field="playlist_title",
        extra_field="channel_id",
    )
    return {"total": len(items), "items": items}


@router.get("/videos")
async def list_videos(
    request: Request,
    q: str | None = None,
    channel: str | None = None,
    status: str | None = None,
    lang: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict:
    """Library rows — joins ES metadata, transcript presence, and Neo4j Document presence per video.
    Channel/`q` filters run in ES; `status`+`lang` are post-filtered in Python (cross-store)."""
    es = service._es()

    # max(0,…) guards against UI bugs sending negative offsets.
    must: list[dict[str, Any]] = []
    if channel:
        must.append({"term": {"channel_id": channel}})
    if q:
        must.append(
            {
                "multi_match": {
                    "query": q,
                    "fields": ["title^3", "description", "channel"],
                    "type": "best_fields",
                },
            }
        )
    query: dict[str, Any] = {"bool": {"must": must}} if must else {"match_all": {}}
    try:
        with infra.elasticsearch.service.operation_span(
            index=infra.elasticsearch.keys.INDEX_METADATA,
            top_k=max(1, min(int(limit), 500)),
        ):
            response = await es.search(
                index=infra.elasticsearch.keys.INDEX_METADATA,
                query=query,
                size=max(1, min(int(limit), 500)),
                from_=max(0, int(offset)),
                sort=[{"_score": "desc"}, {"upload_date": "desc"}],
                _source=[
                    "id",
                    "title",
                    "channel",
                    "channel_id",
                    "duration",
                    "duration_string",
                    "view_count",
                    "like_count",
                    "upload_date",
                    "webpage_url",
                    "thumbnail_url",
                    "playlist_id",
                    "playlist_title",
                    "description",
                ],
            )
    except Exception as e:
        raise HTTPException(
            status_code=503,
            detail=f"Elasticsearch error: {e}",
        )
    hits = response.get("hits", {}).get("hits", [])
    total_from_es = response.get("hits", {}).get("total", {}).get("value", 0)
    video_ids = [h["_id"] for h in hits]

    # 2026-09-15: every indexed video is now listed — a video with a
    # transcript but no Neo4j graph yet ("partial") is still fully
    # queryable via Qdrant/RAG, it just hasn't had entity extraction
    # run. Hard-dropping it here (the OLD behavior) meant ANY gap in
    # Neo4j — a wipe, Neo4j simply not having run yet, or a user who
    # never enabled graph extraction for a batch — made those videos
    # vanish from the Library entirely, even with every filter left on
    # "All". `status` is still a real, explicit filter (see below); it
    # was never meant to be an invisible always-on one.
    video_meta = await service._compute_video_statuses(
        es,
        getattr(request.app.state, "neo4j_graph", None),
        video_ids,
    )

    items: list[dict[str, Any]] = []
    for h in hits:
        src = h["_source"]
        vid = h["_id"]
        m = video_meta.get(vid) or {
            "status": "failed",
            "transcript_langs": [],
            "transcript_length": 0,
            "entity_count": 0,
        }
        row_status = m["status"]
        row_langs = m["transcript_langs"]

        if status and row_status != status:
            continue
        if lang and lang not in row_langs:
            continue

        items.append(
            {
                "video_id": vid,
                "title": src.get("title"),
                "channel": src.get("channel"),
                "channel_id": src.get("channel_id"),
                "duration": src.get("duration"),
                "duration_string": src.get("duration_string"),
                "view_count": src.get("view_count"),
                "like_count": src.get("like_count"),
                "upload_date": src.get("upload_date"),
                "webpage_url": src.get("webpage_url"),
                # yt-dlp stores `thumbnail_url`, not `thumbnail` — the wrong key returns None and renders empty rectangles.
                "thumbnail": domain._absolutize_thumb(src.get("thumbnail_url")),
                "playlist_id": src.get("playlist_id"),
                "playlist_title": src.get("playlist_title"),
                "status": row_status,
                "transcript_langs": row_langs,
                "transcript_length": m["transcript_length"],
                "entity_count": m["entity_count"],
            }
        )

    return {
        "items": items,
        # `total` = ES cardinality for this query (every status included
        # now); `total_raw` kept identical for backward-compat with any
        # caller still reading it.
        "total": total_from_es,
        "total_raw": total_from_es,
        "returned": len(items),
        "offset": offset,
        "limit": limit,
    }


@router.get("/videos/facets")
async def videos_facets(request: Request) -> dict:
    """Facet counts across EVERY indexed video, not just Neo4j-"done"
    ones.

    2026-09-15: previously scoped to done-only video ids — if a video's
    Neo4j processing was behind (or wiped, or never run), its channel
    and language silently vanished from every filter option, and the
    Status filter was permanently stuck offering only "Done" (a fixed
    one-entry list, not a real facet) even though the frontend already
    has CSS for all 3 status pills. Channels/languages now aggregate
    over the whole metadata/transcript indices directly — no id-scoping
    needed since nothing is hidden by status anymore (see
    `list_videos`). Statuses is a REAL 3-way breakdown, computed via the
    same `_compute_video_statuses` `list_videos` uses, so the two can
    never drift apart again."""
    es = service._es()
    out: dict[str, list[dict[str, Any]]] = {
        "channels": [],
        "languages": [],
        "statuses": [],
    }

    try:
        with infra.elasticsearch.service.operation_span(
            index=infra.elasticsearch.keys.INDEX_METADATA,
            top_k=0,
            operation="facet_channels",
        ):
            c_resp = await es.search(
                index=infra.elasticsearch.keys.INDEX_METADATA,
                size=0,
                aggs={
                    "by_channel": {
                        "terms": {"field": "channel_id", "size": 1000},
                        "aggs": {
                            "first_doc": {
                                "top_hits": {
                                    "size": 1,
                                    "_source": ["channel"],
                                },
                            },
                        },
                    },
                },
            )
        buckets = (
            c_resp.get("aggregations", {}).get("by_channel", {}).get("buckets", [])
        )
        for b in buckets:
            key = b.get("key")
            if not key:
                continue
            hits = b.get("first_doc", {}).get("hits", {}).get("hits", [])
            label = (hits[0].get("_source", {}).get("channel") if hits else None) or key
            out["channels"].append(
                {
                    "channel_id": key,
                    "channel": label,
                    "video_count": int(b.get("doc_count", 0)),
                }
            )
        out["channels"].sort(
            key=lambda x: (-int(x.get("video_count") or 0), x.get("channel") or ""),
        )
    except Exception:
        pass

    try:
        with infra.elasticsearch.service.operation_span(
            index=infra.elasticsearch.keys.INDEX_TRANSCRIPTIONS,
            top_k=0,
            operation="facet_languages",
        ):
            t_resp = await es.search(
                index=infra.elasticsearch.keys.INDEX_TRANSCRIPTIONS,
                size=0,
                aggs={
                    "by_lang": {"terms": {"field": "lang", "size": 50}},
                },
            )
        for b in t_resp.get("aggregations", {}).get("by_lang", {}).get("buckets", []):
            out["languages"].append(
                {
                    "key": b["key"],
                    "label": b["key"],
                    "count": int(b.get("doc_count", 0)),
                }
            )
    except Exception:
        pass

    try:
        # Bounded like `list_videos`'s own transcript lookup — fine at
        # this scale (10k id cap); a corpus past that needs a real
        # scroll, not a bigger constant.
        with infra.elasticsearch.service.operation_span(
            index=infra.elasticsearch.keys.INDEX_METADATA,
            top_k=10000,
            operation="facet_status_ids",
        ):
            id_resp = await es.search(
                index=infra.elasticsearch.keys.INDEX_METADATA,
                size=10000,
                _source=False,
            )
        all_ids = [h["_id"] for h in id_resp.get("hits", {}).get("hits", [])]
        video_meta = await service._compute_video_statuses(
            es,
            getattr(request.app.state, "neo4j_graph", None),
            all_ids,
        )
        counts = {"done": 0, "partial": 0, "failed": 0}
        for m in video_meta.values():
            counts[m["status"]] = counts.get(m["status"], 0) + 1
        labels = {"done": "Done", "partial": "Partial", "failed": "Failed"}
        out["statuses"] = [
            {"key": k, "label": labels[k], "count": v}
            for k, v in counts.items()
            if v > 0
        ]
    except Exception:
        pass

    return out


@router.delete("/videos/{video_id}")
async def delete_video(video_id: str, request: Request) -> dict:
    """Drop ES metadata + transcripts, Qdrant points, and Neo4j nodes for one video."""
    if not video_id:
        raise HTTPException(status_code=400, detail="video_id required")
    summary = (
        await domains.ycs.ingestion.source.runtime.pipeline.service.wipe_videos_data(
            video_ids=[video_id],
            neo4j_graph=getattr(request.app.state, "neo4j_graph", None),
        )
    )
    return {"status": "wiped", "summary": summary}


class BulkDeleteRequest(BaseModel):
    video_ids: list[str]


@router.post("/videos/bulk-delete")
async def bulk_delete_videos(
    payload: BulkDeleteRequest,
    request: Request,
) -> dict:
    """Multi-select wipe. POST (not DELETE) because HTTP DELETE doesn't reliably carry a body."""
    if not payload.video_ids:
        return {"status": "noop", "summary": {"video_ids": []}}
    summary = (
        await domains.ycs.ingestion.source.runtime.pipeline.service.wipe_videos_data(
            video_ids=payload.video_ids,
            neo4j_graph=getattr(request.app.state, "neo4j_graph", None),
        )
    )
    return {"status": "wiped", "summary": summary}
