"""ycs/agents — Pydantic request schemas for the agentic-RAG endpoints."""
from __future__ import annotations
import domains

from typing import Annotated, Literal

from pydantic import BaseModel, Field


# Agentic RAG Requests
class RAGSearchRequest(BaseModel):
    """Adaptive RAG question. `force_mode` overrides auto-classification (fast/standard/deep)."""
    question: Annotated[
        domains.ycs.source.content.schemas.NonEmptyStr,
        Field(max_length = domains.ycs.ask.rag.adaptive.params.MAX_QUESTION_CHARS),
    ]
    # `thread_id` accepts the soft-empty sentinels ("" or "default") the
    # handler treats as "no thread, no cache, no history" — Pydantic's
    # NonEmptyStr would 422 on "" and the frontend has to special-case it.
    thread_id: str = Field(
        default = "default",
        max_length = domains.ycs.ask.rag.adaptive.params.MAX_THREAD_ID_CHARS,
    )
    max_retries: int = Field(
        default = domains.ycs.ask.rag.adaptive.params.MAX_RETRIES,
        ge = 0,
        le = domains.ycs.ask.rag.adaptive.params.MAX_RETRIES,
    )
    force_mode:  Literal["fast", "standard", "deep"] | None = None
    channel_ids: Annotated[
        list[Annotated[
            domains.ycs.source.content.schemas.NonEmptyStr,
            Field(max_length = domains.ycs.ask.rag.adaptive.params.MAX_CHANNEL_ID_CHARS),
        ]] | None,
        Field(max_length = domains.ycs.ask.rag.adaptive.params.MAX_CHANNEL_IDS),
    ] = None
    # 2026-09-16: the plan-preview/approval UI was removed — DEEP now
    # always runs straight through, same as FAST/STANDARD. This still
    # accepts a caller-supplied plan (skips the `plan_research` LLM
    # call) for programmatic use; nothing in the frontend populates it
    # anymore.
    sub_questions: Annotated[
        list[Annotated[
            domains.ycs.source.content.schemas.NonEmptyStr,
            Field(max_length = domains.ycs.ask.rag.adaptive.params.MAX_SUB_QUESTION_CHARS),
        ]] | None,
        Field(max_length = domains.ycs.ask.rag.adaptive.params.MAX_SUB_QUESTIONS),
    ] = None


# Ingestion
class IngestRequest(BaseModel):
    """Request to ingest transcripts from ES into Qdrant.
    If `video_ids` is None, ingests ALL transcripts in ES."""
    video_ids:     list[domains.ycs.source.content.schemas.NonEmptyStr] | None = None
    chunk_size:    int                      = domains.ycs.ingestion.chunker.params.CHUNK_SIZE_CHARS
    chunk_overlap: int                      = domains.ycs.ingestion.chunker.params.CHUNK_OVERLAP_CHARS


# Knowledge Graph
class GraphIngestRequest(BaseModel):
    """Request to extract entities from full transcripts into Neo4j.
    If `video_ids` is None, processes ALL transcripts in ES.
    `batch_size` controls concurrent LLM calls per batch."""
    video_ids:  list[domains.ycs.source.content.schemas.NonEmptyStr] | None = None
    batch_size: int                      = 3


# Full Pipeline (Celery chain: extract → Qdrant → Neo4j)
class PipelineRequest(BaseModel):
    """Full channel pipeline: extract → ingest vectors → ingest graph."""
    channel_id:            domains.ycs.source.content.schemas.NonEmptyStr
    max_results:           int  = 0
    include_transcription: bool = True
    include_qdrant:        bool = True
    include_graph:         bool = False


# Feedback
class AskFeedbackRequest(BaseModel):
    """User rating for an ask turn. `trace_id` is the 32-hex OTel trace id
    returned as `trace_id` in the `/search` response; `rating` is 0.0 (bad)
    to 1.0 (good). Lands as a `user.feedback` score on the trace."""
    trace_id: str   = Field(pattern = r"^[0-9a-f]{32}$")
    rating:   float = Field(ge = 0.0, le = 1.0)
    comment:  str   = ""
