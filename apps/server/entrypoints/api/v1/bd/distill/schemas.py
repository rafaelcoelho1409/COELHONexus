"""Wire contracts for Book Distiller Distill lifecycle routes."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict


class StartRequest(BaseModel):
    ingestion_ai_run_id: str | None = None


class GraphNode(BaseModel):
    model_config = ConfigDict(extra = "forbid")

    id: str
    label: str
    kind: Literal["stage", "control", "subgraph", "boundary"]
    replayable: bool


class GraphEdge(BaseModel):
    model_config = ConfigDict(extra = "forbid")

    source: str
    target: str
    kind: Literal["direct", "conditional", "fanout", "join"]
    conditional: bool


class GraphLevel(BaseModel):
    model_config = ConfigDict(extra = "forbid")

    id: str
    label: str
    nodes: list[GraphNode]
    edges: list[GraphEdge]


class GraphManifest(BaseModel):
    model_config = ConfigDict(extra = "forbid")

    workflow_version: str
    root_graph_id: str
    graphs: list[GraphLevel]


class Capabilities(BaseModel):
    execution_enabled: bool
    graph: GraphManifest


class RunStart(BaseModel):
    status: Literal["queued"]
    book_id: str
    extraction_run_id: str
    ingestion_ai_run_id: str
    run_id: str


class CancelResponse(BaseModel):
    book_id: str
    run_id: str
    status: str


class WipeResponse(BaseModel):
    book_id: str
    run_id: str
    wiped: bool
    objects_deleted: int
