from collections.abc import Mapping, Sequence
from typing import Protocol

from rag.domain.search_types import Candidate, EmbeddedQuery, Passage, ScoredChunk


class Retriever(Protocol):
    @property
    def name(self) -> str: ...

    def retrieve(self, query: EmbeddedQuery, limit: int) -> list[Candidate]: ...


class Fusion(Protocol):
    def fuse(self, rankings: Mapping[str, Sequence[Candidate]]) -> list[ScoredChunk]: ...


class Reranker(Protocol):
    @property
    def name(self) -> str: ...

    def rerank(self, query: str, passages: Sequence[Passage]) -> list[Passage]: ...
