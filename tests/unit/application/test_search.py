"""The order of steps in a search, with hand-made candidates."""

from collections.abc import Mapping, Sequence
from uuid import UUID, uuid4

import pytest

from rag.application.search import NoReranker, SearchKnowledge
from rag.domain.fusion import ReciprocalRankFusion
from rag.domain.search_types import (
    Candidate,
    EmbeddedQuery,
    Passage,
    PassageRecord,
    SearchOrigin,
    SearchQuery,
    SearchResult,
)
from rag.domain.types import Vector
from tests.fakes import HashEmbedder


def record(
    uri: str, start: int = 0, end: int = 100, heading: str = "H", similarity: float = 0.8
) -> PassageRecord:
    return PassageRecord(
        chunk_id=uuid4(), source_uri=uri, public_url=None, heading_path=("T", heading),
        content="x" * (end - start), char_start=start, char_end=end, similarity=similarity,
    )  # fmt: skip


class Fixed:
    def __init__(self, name: str, records: Sequence[PassageRecord]) -> None:
        self.name = name
        self.records = records
        self.queries: list[EmbeddedQuery] = []

    def retrieve(self, query: EmbeddedQuery, limit: int) -> list[Candidate]:
        self.queries.append(query)
        ids = [item.chunk_id for item in self.records[:limit]]
        return [Candidate(chunk_id=item, rank=rank) for rank, item in enumerate(ids, start=1)]


class Store:
    def __init__(self, records: Sequence[PassageRecord]) -> None:
        self.records = {item.chunk_id: item for item in records}

    def load(self, ids: Sequence[UUID], query_vector: Vector) -> Mapping[UUID, PassageRecord]:
        return {key: self.records[key] for key in ids if key in self.records}


class Traces:
    def __init__(self, error: Exception | None = None) -> None:
        self.saved: list[SearchResult] = []
        self.error = error

    def save_search(
        self, query: SearchQuery, result: SearchResult, config: dict[str, object]
    ) -> None:
        if self.error:
            raise self.error
        self.saved.append(result)


class Reversed:
    name = "reversed"

    def rerank(self, query: str, passages: Sequence[Passage]) -> list[Passage]:
        return list(passages)[::-1]


def search(
    *lists: Sequence[PassageRecord], text: str = "q", top_k: int = 8,
    traces: Traces | None = None, reranker: NoReranker | Reversed | None = None,
    weak_below: float = 0.0,
) -> SearchResult:  # fmt: skip
    retrievers = [Fixed(str(number), records) for number, records in enumerate(lists)]
    use_case = SearchKnowledge(
        HashEmbedder(), retrievers, ReciprocalRankFusion(), reranker or NoReranker(),
        Store([item for records in lists for item in records]), traces or Traces(),
        weak_below=weak_below,
    )  # fmt: skip
    return use_case.run(SearchQuery(text=text, top_k=top_k, origin=SearchOrigin.MCP))


def uris(result: SearchResult) -> list[str]:
    return [passage.source_uri for passage in result.passages]


def test_passages_are_ranked_and_limited() -> None:
    records = [record(f"{number}.md") for number in range(5)]
    result = search(records, top_k=3)
    assert uris(result) == ["0.md", "1.md", "2.md"]
    assert [passage.rank for passage in result.passages] == [1, 2, 3]
    assert result.passages[0].ranks == {"0": 1}


def test_overlapping_pieces_of_one_section_are_not_both_returned() -> None:
    first, overlapping = record("a.md", 0, 100), record("a.md", 40, 140)
    neighbour, other_page = record("a.md", 90, 190), record("b.md", 0, 100)
    result = search([first, overlapping, neighbour, other_page])
    assert [(p.source_uri, p.char_start) for p in result.passages] == [
        ("a.md", 0), ("a.md", 90), ("b.md", 0),
    ]  # fmt: skip


def test_a_dropped_duplicate_makes_room_for_the_next() -> None:
    records = [record("a.md", 0, 100), record("a.md", 10, 110), record("b.md")]
    assert uris(search(records, top_k=2)) == ["a.md", "b.md"]


def test_same_text_on_two_pages_is_kept_twice() -> None:
    # Kafka and Redis describe `ip_filter` with the same words; the page makes the difference.
    assert uris(search([record("kafka.md"), record("redis.md")])) == ["kafka.md", "redis.md"]


def test_reranker_decides_the_final_order() -> None:
    records = [record("a.md", 0, 10), record("b.md", 0, 20), record("c.md", 0, 30)]
    result = search(records, reranker=Reversed(), top_k=2)
    assert uris(result) == ["c.md", "b.md"]
    assert [passage.rank for passage in result.passages] == [1, 2]


def test_weak_match_depends_on_the_best_similarity() -> None:
    assert search([record("a.md", similarity=0.4)], weak_below=0.5).weak_match
    assert not search([record("a.md", similarity=0.6)], weak_below=0.5).weak_match


def test_nothing_found_is_a_weak_match() -> None:
    result = search([])
    assert result.passages == ()
    assert result.weak_match


def test_names_in_the_query_reach_the_retrievers() -> None:
    retriever = Fixed("x", [])
    SearchKnowledge(
        HashEmbedder(), [retriever], ReciprocalRankFusion(), NoReranker(), Store([]), Traces(),
        weak_below=0,
    ).run(SearchQuery(text="what is log.retention.ms", origin=SearchOrigin.MCP))  # fmt: skip
    assert retriever.queries[0].identifiers == {"log.retention.ms"}


def test_trace_is_saved_with_what_was_returned() -> None:
    traces = Traces()
    result = search([record("a.md")], traces=traces)
    assert traces.saved == [result]
    assert {"embed", "0", "total"} <= set(result.timings_ms)


def test_results_come_back_when_saving_the_trace_fails(
    caplog: pytest.LogCaptureFixture,
) -> None:
    result = search([record("a.md")], traces=Traces(RuntimeError("disk full")))
    assert uris(result) == ["a.md"]
    assert "trace not saved" in caplog.text
