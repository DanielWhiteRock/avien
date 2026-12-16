"""From a question to ranked passages."""

import logging
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from uuid import uuid4

from rag.domain.fusion import ReciprocalRankFusion
from rag.domain.identifiers import extract_identifiers
from rag.domain.ports.ingestion import Embedder
from rag.domain.ports.search import Reranker, Retriever
from rag.domain.ports.storage import PassageReader, TraceWriter
from rag.domain.search_types import (
    EmbeddedQuery,
    Passage,
    PassageRecord,
    ScoredChunk,
    SearchQuery,
    SearchResult,
)

log = logging.getLogger(__name__)


class NoReranker:
    name = "none"

    def rerank(self, query: str, passages: Sequence[Passage]) -> list[Passage]:
        return list(passages)


class Stopwatch:
    def __init__(self) -> None:
        self.ms: dict[str, float] = {}

    @contextmanager
    def measure(self, name: str) -> Iterator[None]:
        started = time.perf_counter()
        yield
        self.ms[name] = round((time.perf_counter() - started) * 1000, 1)


def _mostly_same(one: PassageRecord, other: PassageRecord) -> bool:
    """Two pieces of one long section that share more than half of the shorter one."""
    if (one.source_uri, one.heading_path) != (other.source_uri, other.heading_path):
        return False
    shared = min(one.char_end, other.char_end) - max(one.char_start, other.char_start)
    shorter = min(one.char_end - one.char_start, other.char_end - other.char_start)
    return shared > shorter / 2


class SearchKnowledge:
    def __init__(
        self,
        embedder: Embedder,
        retrievers: Sequence[Retriever],
        fusion: ReciprocalRankFusion,
        reranker: Reranker,
        passages: PassageReader,
        traces: TraceWriter,
        weak_below: float,
        candidates: int = 50,
    ) -> None:
        self._embedder = embedder
        self._retrievers = retrievers
        self._fusion = fusion
        self._reranker = reranker
        self._passages = passages
        self._traces = traces
        self._weak_below = weak_below
        self._candidates = candidates

    @property
    def config(self) -> dict[str, object]:
        """What has to be known to repeat a search; stored with every trace."""
        return {
            "model": self._embedder.model.name,
            "retrievers": [retriever.name for retriever in self._retrievers],
            "fusion_k": self._fusion.k,
            "weights": self._fusion.weights,
            "reranker": self._reranker.name,
            "candidates": self._candidates,
            "weak_below": self._weak_below,
        }

    def run(self, query: SearchQuery) -> SearchResult:
        watch = Stopwatch()
        with watch.measure("total"):
            with watch.measure("embed"):
                vector = self._embedder.embed_query(query.text)
            embedded = EmbeddedQuery(
                text=query.text,
                vector=vector,
                identifiers=extract_identifiers(query.text),
                collection=query.collection,
            )
            rankings = {}
            for retriever in self._retrievers:
                with watch.measure(retriever.name):
                    rankings[retriever.name] = retriever.retrieve(embedded, self._candidates)
            fused = self._fusion.fuse(rankings)[: self._candidates]
            with watch.measure("load"):
                found = self._load(fused, embedded)
            with watch.measure("rerank"):
                ordered = self._reranker.rerank(query.text, found)
        passages = tuple(
            passage.model_copy(update={"rank": rank})
            for rank, passage in enumerate(ordered[: query.top_k], start=1)
        )
        closest = max((passage.similarity for passage in found), default=0.0)
        result = SearchResult(
            search_id=uuid4(),
            passages=passages,
            weak_match=not passages or closest < self._weak_below,
            timings_ms=watch.ms,
        )
        self._save(query, result)
        return result

    def _load(self, fused: Sequence[ScoredChunk], query: EmbeddedQuery) -> list[Passage]:
        records = self._passages.load([item.chunk_id for item in fused], query.vector)
        kept: list[Passage] = []
        for item in fused:
            record = records.get(item.chunk_id)  # gone if its source was just replaced
            if record is None or any(_mostly_same(record, other) for other in kept):
                continue
            kept.append(
                Passage(
                    **record.model_dump(), rank=len(kept) + 1, score=item.score, ranks=item.ranks
                )
            )
        return kept

    def _save(self, query: SearchQuery, result: SearchResult) -> None:
        extra = {
            "search_id": str(result.search_id),
            "results": len(result.passages),
            "weak_match": result.weak_match,
            "timings_ms": result.timings_ms,
        }
        log.info("search", extra=extra)
        try:
            self._traces.save_search(query, result, self.config)
        except Exception:  # a lost trace must not cost the user the answer
            log.exception("trace not saved", extra={"search_id": str(result.search_id)})
