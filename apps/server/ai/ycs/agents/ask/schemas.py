"""Validated model boundaries for YCS Ask agents."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class GraphSearchHints(BaseModel):
    """Compact Neo4j hints derived from YCS transcript questions."""

    entity_terms: list[str] = Field(default_factory=list, max_length=8)
    entity_types: list[str] = Field(default_factory=list, max_length=8)
    relationship_terms: list[str] = Field(default_factory=list, max_length=8)
    relationship_direction: Literal["incoming", "outgoing", "either"] = "either"


class AskPlan(BaseModel):
    mode: Literal["fast", "standard", "deep"]
    intent: Literal["transcript", "conversation"] = "transcript"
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
    neo4j_intent: GraphSearchHints = Field(default_factory=GraphSearchHints)


class ResearchPlan(BaseModel):
    """Focused transcript-search facets for the YCS Ask fallback planner."""

    sub_questions: list[str] = Field(
        min_length=3,
        max_length=5,
        description="Three to five focused sub-questions for transcript research.",
    )
    strategy: str = Field(
        min_length=1,
        max_length=500,
        description="A brief plan for searching the transcript corpus.",
    )


class QueryClassification(BaseModel):
    """Intent, retrieval effort, and channel scope selected for YCS Ask."""

    intent: Literal["corpus", "conversation"] = "corpus"
    mode: str = Field(
        description=(
            "Retrieval effort: 'fast' for a simple corpus lookup, "
            "'standard' for ordinary evidence QA, 'deep' for analytical QA"
        ),
    )
    reasoning: str = Field(description="Brief explanation of why this mode was chosen")
    sub_questions: list[str] = Field(
        description=(
            "For 'deep' mode: 3-5 focused sub-questions to investigate. "
            "Return [] for 'fast' or 'standard' mode."
        ),
    )
    channel_names: list[str] = Field(
        description=(
            "Channel or person names mentioned in the query "
            "(for scope filtering). Return [] if none."
        ),
    )


class ContextualizedQuestion(BaseModel):
    """Standalone form of a question that may refer to earlier turns."""

    rewritten_question: str = Field(
        description=(
            "The new question rewritten as a standalone question, or unchanged "
            "when it does not refer to prior conversation context."
        ),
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


class EvidenceAnswer(BaseModel):
    claims: list[EvidenceClaim] = Field(
        max_length=12,
        description=(
            "Concise atomic claims supported by supplied records. Return supported partial claims even "
            "when overall corpus coverage is incomplete; each claim must cite exact evidence IDs."
        ),
    )
    abstention_reason: str = Field(
        max_length=500,
        description=(
            "When no supplied record supports any answer claim, explain that limitation "
            "within the scope of the retrieved evidence; otherwise return an empty string."
        ),
    )


class EvidenceGrades(BaseModel):
    relevant_evidence_ids: list[str] = Field(
        max_length=12,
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
        max_length=240,
        description=(
            "One short sentence (240 characters max) about scope and the main evidence gap; "
            "do not include hidden reasoning."
        ),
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

    @field_validator("reasoning", mode="before")
    @classmethod
    def bound_reasoning(cls, value: object) -> object:
        """Truncate verbose provider output without losing the coverage decision."""
        if isinstance(value, str) and len(value) > 240:
            return f"{value[:237].rstrip()}..."
        return value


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
    confidence_score: float = Field(ge=0.0, le=1.0)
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
