"""Queries, passages and their traces."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import Field, field_validator

from rag.domain.types import FrozenModel, Vector


class SearchOrigin(StrEnum):
    MCP = "mcp"
    CLI = "cli"
    EVAL = "eval"


class SearchQuery(FrozenModel):
    text: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=8, ge=1, le=20)
    collection: str | None = None
    origin: SearchOrigin

    @field_validator("text")
    @classmethod
    def _not_blank(cls, text: str) -> str:
        text = text.replace("\x00", "")
        if not text.strip():
            raise ValueError("the query is empty")
        return text


class EmbeddedQuery(FrozenModel):
    text: str
    vector: Vector
    identifiers: frozenset[str]
    collection: str | None


class Candidate(FrozenModel):
    """One retriever's opinion of one chunk. Rank 1 is best."""

    chunk_id: UUID
    rank: int


class ScoredChunk(FrozenModel):
    chunk_id: UUID
    score: float
    ranks: dict[str, int]


class PassageRecord(FrozenModel):
    """A chunk as stored, with its similarity to the query."""

    chunk_id: UUID
    source_uri: str
    public_url: str | None
    heading_path: tuple[str, ...]
    content: str
    char_start: int
    char_end: int
    similarity: float


class Passage(PassageRecord):
    """What a caller receives."""

    rank: int
    score: float
    ranks: dict[str, int]


class SearchResult(FrozenModel):
    search_id: UUID
    passages: tuple[Passage, ...]
    weak_match: bool
    timings_ms: dict[str, float]


class SourceSummary(FrozenModel):
    uri: str
    title: str
    collection: str
    media_type: str
    chunk_count: int
    updated_at: datetime


class SourcePage(FrozenModel):
    totals: dict[str, int]
    """Sources per collection, over the whole index."""
    items: tuple[SourceSummary, ...]
    next_cursor: str | None


class SourceDocument(FrozenModel):
    uri: str
    title: str
    public_url: str | None
    content: str


class SourceExcerpt(FrozenModel):
    """Part of a document, and where the rest is."""

    uri: str
    title: str
    public_url: str | None
    text: str
    offset: int
    total_chars: int
    next_offset: int | None


class SearchSummary(FrozenModel):
    search_id: UUID
    origin: SearchOrigin
    query: str
    result_count: int
    weak_match: bool
    total_ms: float
    created_at: datetime


class TracedResult(FrozenModel):
    rank: int
    source_uri: str
    heading_path: tuple[str, ...]
    score: float
    similarity: float
    ranks: dict[str, int]


class SearchTrace(SearchSummary):
    config: dict[str, object]
    timings_ms: dict[str, float]
    results: tuple[TracedResult, ...]
