from typing import Any

from pydantic import BaseModel


class Node(BaseModel):
    id: str
    label: str
    type: str
    description: str | None = None
    metadata: dict[str, Any] | None = None
    highlighted: bool = False


class Edge(BaseModel):
    id: str | None = None
    source: str
    target: str
    label: str | None = None
    weight: float | None = None
    keywords: list[str] | None = None
    metadata: dict[str, Any] | None = None
    highlighted: bool = False


class Graph(BaseModel):
    nodes: list[Node]
    edges: list[Edge]


class GraphQuery(BaseModel):
    query: str
    top_k: int | None = 20


class ToolSearchRequest(BaseModel):
    query: str


class ToolKeywordsRequest(BaseModel):
    text: str


class ToolInspectRequest(BaseModel):
    query: str
    chunks: int = 5
