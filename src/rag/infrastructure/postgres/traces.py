"""What was searched, what came back and how long it took."""

from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from rag.domain.search_types import (
    SearchQuery,
    SearchResult,
    SearchSummary,
    SearchTrace,
    TracedResult,
)
from rag.infrastructure.postgres.pool import Database

_SUMMARY = """
select id as search_id, origin, query, weak_match, created_at,
       coalesce((timings_ms ->> 'total')::float, 0) as total_ms,
       (select count(*) from search_results r where r.search_id = s.id) as result_count
from searches s
"""
_METRICS = """
select
    (select count(*) from sources) as sources,
    (select count(*) from chunks) as chunks,
    (select count(*) from ingest_files f join ingest_runs r on r.id = f.ingest_run_id
     where f.status = 'failed') as failed_files,
    count(*) as searches,
    count(*) filter (where weak_match) as weak_matches,
    percentile_cont(0.5) within group (order by (timings_ms ->> 'total')::float) as p50_ms,
    percentile_cont(0.95) within group (order by (timings_ms ->> 'total')::float) as p95_ms
from searches
"""


class PostgresTraces:
    def __init__(self, database: Database) -> None:
        self._database = database

    def save_search(
        self, query: SearchQuery, result: SearchResult, config: dict[str, object]
    ) -> None:
        with self._database.connection() as conn:
            conn.execute(
                "insert into searches "
                "(id, origin, query, top_k, collection, config, timings_ms, weak_match) "
                "values (%s, %s, %s, %s, %s, %s, %s, %s)",
                [
                    result.search_id, query.origin, query.text, query.top_k,
                    query.collection, Jsonb(config), Jsonb(result.timings_ms), result.weak_match,
                ],
            )  # fmt: skip
            conn.cursor().executemany(
                "insert into search_results (id, search_id, rank, chunk_id, source_uri, "
                "heading_path, char_start, char_end, score, similarity, ranks) "
                # The chunk may have been replaced since it was read.
                "values (%s, %s, %s, (select id from chunks where id = %s), "
                "%s, %s, %s, %s, %s, %s, %s)",
                [
                    [
                        uuid4(), result.search_id, item.rank, item.chunk_id, item.source_uri,
                        list(item.heading_path), item.char_start, item.char_end, item.score,
                        item.similarity, Jsonb(item.ranks),
                    ]
                    for item in result.passages
                ],
            )  # fmt: skip

    def searches(self, limit: int) -> list[SearchSummary]:
        with self._database.connection() as conn:
            rows = conn.execute(_SUMMARY + "order by created_at desc limit %s", [limit]).fetchall()
        return [SearchSummary.model_validate(row) for row in rows]

    def search(self, search_id: UUID) -> SearchTrace | None:
        with self._database.connection() as conn:
            summary = conn.execute(_SUMMARY + "where id = %s", [search_id]).fetchone()
            if summary is None:
                return None
            details = conn.execute(
                "select config, timings_ms from searches where id = %s", [search_id]
            ).fetchone()
            rows = conn.execute(
                "select rank, source_uri, heading_path, score, similarity, ranks "
                "from search_results where search_id = %s order by rank",
                [search_id],
            ).fetchall()
        results = tuple(TracedResult.model_validate(row) for row in rows)
        return SearchTrace.model_validate({**summary, **(details or {}), "results": results})

    def metrics(self) -> dict[str, object]:
        with self._database.connection() as conn:
            return conn.execute(_METRICS).fetchone() or {}
