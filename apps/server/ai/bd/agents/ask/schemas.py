"""Validated model boundaries for the BD Ask agents."""

from __future__ import annotations
import domains

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class AskPlan(BaseModel):
    mode: Literal["fast", "standard", "deep"]
    intent: Literal["book", "conversation"] = "book"
    use_external_search: bool = False
    external_search_query: str = Field(default="", max_length=400)
    sub_questions: list[str] = Field(
        default_factory=list,
        max_length=5,
        description=(
            "Up to five distinct evidence-search facets for Deep mode; use fewer when they cover the question."
        ),
    )
    strategy: str = Field(max_length=500)
    neo4j_intent: domains.bd.ingestion.source.retrieval.schemas.Neo4jQueryIntent = Field(
        default_factory=domains.bd.ingestion.source.retrieval.schemas.Neo4jQueryIntent,
    )


class EvidenceClaim(BaseModel):
    text: str = Field(
        min_length=1,
        max_length=2000,
        description="One concise, atomic factual sentence supported by the listed records.",
    )
    evidence_ids: list[str] = Field(
        min_length=1,
        max_length=6,
        description="Exact IDs of the supplied records that directly support this sentence.",
    )


class EvidenceFacetAnswer(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    answer: str = Field(
        min_length=1,
        max_length=1200,
        description="A concise answer to this planned sub-question, or an evidence-based limitation.",
    )
    evidence_ids: list[str] = Field(
        default_factory=list,
        max_length=6,
        description="Exact IDs of supplied records that directly support this sub-answer.",
    )


class EvidenceAnswer(BaseModel):
    claims: list[EvidenceClaim] = Field(
        max_length=12,
        description="Atomic answer sentences, each paired with its own supporting evidence IDs.",
    )
    sub_answers: list[EvidenceFacetAnswer] = Field(
        default_factory=list,
        max_length=5,
        description="For Deep mode, one concise, evidence-grounded answer for each planned sub-question.",
    )
    abstention_reason: str = Field(
        default="",
        max_length=500,
        description=(
            "When no supplied record supports any answer claim, explain that limitation "
            "within the scope of the retrieved evidence; otherwise return an empty string."
        ),
    )


class EvidenceGrades(BaseModel):
    relevant_evidence_ids: list[str] = Field(
        max_length=20,
        description="Exact IDs of records that materially help answer the original question or a required facet.",
    )
    coverage: Literal["adequate", "partial", "insufficient"] = Field(
        description=(
            "Coverage of the original question at its requested scope: adequate when evidence directly supports "
            "all material facets, partial when useful evidence leaves material gaps, and insufficient when no "
            "usable evidence supports an answer. Relevance alone does not establish coverage."
        ),
    )
    reasoning: str = Field(
        description="Concise explanation of the support, scope assessed, and remaining evidence gaps."
    )
    followup_queries: list[str] = Field(
        default_factory=list,
        max_length=2,
        description=(
            "For partial or insufficient coverage, provide up to two distinct, focused search queries "
            "for the most important missing facets, anchored to the original question. Avoid repeating "
            "existing searches. Return an empty list when coverage is adequate."
        ),
    )


class EvidenceClaimReview(BaseModel):
    claim_index: int = Field(ge=0, le=11)
    supported: bool
    reasoning: str = Field(max_length=240)

    @field_validator("reasoning", mode="before")
    @classmethod
    def bound_reasoning(cls, value: object) -> object:
        """Keep verbose model explanations from invalidating an otherwise sound review."""
        if isinstance(value, str) and len(value) > 240:
            return f"{value[:237].rstrip()}..."
        return value


class EvidenceAssessment(BaseModel):
    confidence_score: float = Field(
        ge=0.0,
        le=1.0,
        description=(
            "Confidence that the reviewed answer claims follow from their cited evidence; "
            "do not use this score to represent completeness of the original question."
        ),
    )
    claim_reviews: list[EvidenceClaimReview] = Field(
        min_length=1,
        max_length=12,
        description="Exactly one support review for every supplied claim index.",
    )
    reasoning: str = Field(
        max_length=500,
        description="One concise summary of the support decision and any important gap.",
    )

    @field_validator("reasoning", mode="before")
    @classmethod
    def bound_reasoning(cls, value: object) -> object:
        """Bound the overall explanation before normal field validation runs."""
        if isinstance(value, str) and len(value) > 500:
            return f"{value[:497].rstrip()}..."
        return value
