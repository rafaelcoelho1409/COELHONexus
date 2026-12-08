"""YCS Ask API schemas."""

from __future__ import annotations
import ai, domains

from typing import Annotated, Literal

from pydantic import BaseModel, Field


class RAGSearchRequest(BaseModel):
    """Adaptive RAG question. `force_mode` overrides auto-classification (fast/standard/deep)."""

    question: Annotated[
        domains.ycs.source.source.content.schemas.NonEmptyStr,
        Field(max_length=ai.ycs.nodes.ask.adaptive.main.params.MAX_QUESTION_CHARS),
    ]
    # `thread_id` accepts the soft-empty sentinels ("" or "default") the
    # handler treats as "no thread, no cache, no history" — Pydantic's
    # NonEmptyStr would 422 on "" and the frontend has to special-case it.
    thread_id: str = Field(
        default="default",
        max_length=ai.ycs.nodes.ask.adaptive.main.params.MAX_THREAD_ID_CHARS,
    )
    max_retries: int = Field(
        default=ai.ycs.nodes.ask.adaptive.main.params.MAX_RETRIES,
        ge=0,
        le=ai.ycs.nodes.ask.adaptive.main.params.MAX_RETRIES,
    )
    force_mode: Literal["fast", "standard", "deep"] | None = None
    channel_ids: Annotated[
        list[
            Annotated[
                domains.ycs.source.source.content.schemas.NonEmptyStr,
                Field(
                    max_length=ai.ycs.nodes.ask.adaptive.main.params.MAX_CHANNEL_ID_CHARS
                ),
            ]
        ]
        | None,
        Field(max_length=ai.ycs.nodes.ask.adaptive.main.params.MAX_CHANNEL_IDS),
    ] = None
    # 2026-09-16: the plan-preview/approval UI was removed — DEEP now
    # always runs straight through, same as FAST/STANDARD. This still
    # accepts a caller-supplied plan (skips the `plan_research` LLM
    # call) for programmatic use; nothing in the frontend populates it
    # anymore.
    sub_questions: Annotated[
        list[
            Annotated[
                domains.ycs.source.source.content.schemas.NonEmptyStr,
                Field(
                    max_length=ai.ycs.nodes.ask.adaptive.main.params.MAX_SUB_QUESTION_CHARS
                ),
            ]
        ]
        | None,
        Field(max_length=ai.ycs.nodes.ask.adaptive.main.params.MAX_SUB_QUESTIONS),
    ] = None


class AskFeedbackRequest(BaseModel):
    """User rating for an ask turn. `trace_id` is the 32-hex OTel trace id
    returned as `trace_id` in the `/search` response; `rating` is 0.0 (bad)
    to 1.0 (good). Lands as a `user.feedback` score on the trace."""

    trace_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    rating: float = Field(ge=0.0, le=1.0)
    comment: str = ""
