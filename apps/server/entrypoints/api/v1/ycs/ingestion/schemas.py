"""YCS ingestion API schemas."""
from __future__ import annotations
import domains

from pydantic import BaseModel


class IngestRequest(BaseModel):
    """Request to ingest transcripts from ES into Qdrant.
    If `video_ids` is None, ingests ALL transcripts in ES."""
    video_ids:     list[domains.ycs.source.source.content.schemas.NonEmptyStr] | None = None
    chunk_size:    int                      = domains.ycs.ingestion.source.chunking.params.CHUNK_SIZE_CHARS
    chunk_overlap: int                      = domains.ycs.ingestion.source.chunking.params.CHUNK_OVERLAP_CHARS


class GraphIngestRequest(BaseModel):
    """Request to extract entities from full transcripts into Neo4j.
    If `video_ids` is None, processes ALL transcripts in ES.
    `batch_size` controls concurrent LLM calls per batch."""
    video_ids:  list[domains.ycs.source.source.content.schemas.NonEmptyStr] | None = None
    batch_size: int                      = 3


class PipelineRequest(BaseModel):
    """Full channel pipeline: extract → ingest vectors → ingest graph."""
    channel_id:            domains.ycs.source.source.content.schemas.NonEmptyStr
    max_results:           int  = 0
    include_transcription: bool = True
    include_qdrant:        bool = True
    include_graph:         bool = False