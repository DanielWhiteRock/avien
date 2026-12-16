from datetime import UTC, datetime
from uuid import uuid4

import psycopg

from rag.domain.search_types import Passage, SearchOrigin, SearchQuery, SearchResult
from rag.infrastructure.postgres.pool import Database
from rag.infrastructure.postgres.sources import PostgresSources
from rag.infrastructure.postgres.traces import PostgresTraces
from tests.integration.store import store


def save(
    database: Database, db: psycopg.Connection, text: str = "q", ms: float = 10
) -> SearchResult:
    row = db.execute("select c.id from chunks c limit 1").fetchone()
    assert row is not None
    passage = Passage(
        chunk_id=row[0], source_uri="a.md", public_url=None, heading_path=("T",), content="x",
        char_start=0, char_end=1, similarity=0.5, rank=1, score=0.03, ranks={"vector": 1},
    )  # fmt: skip
    result = SearchResult(
        search_id=uuid4(), passages=(passage,), weak_match=False, timings_ms={"total": ms}
    )
    query = SearchQuery(text=text, origin=SearchOrigin.MCP)
    PostgresTraces(database).save_search(query, result, {"reranker": "none"})
    return result


def test_trace_tells_what_was_asked_and_returned(
    database: Database, db: psycopg.Connection
) -> None:
    store(database, "a.md", "x")
    result = save(database, db, "how many?")
    traces = PostgresTraces(database)
    (summary,) = traces.searches(10)
    assert (summary.query, summary.result_count, summary.total_ms) == ("how many?", 1, 10)
    assert (datetime.now(UTC) - summary.created_at).total_seconds() < 60
    trace = traces.search(result.search_id)
    assert trace is not None
    assert trace.config == {"reranker": "none"}
    assert trace.results[0].ranks == {"vector": 1}
    assert traces.search(uuid4()) is None


def test_trace_survives_the_deletion_of_its_source(
    database: Database, db: psycopg.Connection
) -> None:
    store(database, "a.md", "x")
    result = save(database, db)
    PostgresSources(database).delete("a.md")
    trace = PostgresTraces(database).search(result.search_id)
    assert trace is not None
    assert trace.results[0].source_uri == "a.md"


def test_metrics_summarise_the_index_and_the_searches(
    database: Database, db: psycopg.Connection
) -> None:
    empty = PostgresTraces(database).metrics()
    assert (empty["searches"], empty["p95_ms"], empty["chunks"]) == (0, None, 0)
    store(database, "a.md", "x")
    for ms in range(1, 101):
        save(database, db, ms=ms)
    metrics = PostgresTraces(database).metrics()
    assert (metrics["searches"], metrics["weak_matches"], metrics["sources"]) == (100, 0, 1)
    assert metrics["p50_ms"] == 50.5
    assert 95 <= float(str(metrics["p95_ms"])) <= 96
