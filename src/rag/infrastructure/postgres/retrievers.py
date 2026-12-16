"""Three ways to find chunks. Each returns its own ranking; fusion combines them."""

from typing import LiteralString

from rag.domain.search_types import Candidate, EmbeddedQuery
from rag.infrastructure.postgres.pool import Database, vector_literal

_IN_COLLECTION: LiteralString = """
(%(collection)s::text is null or c.source_id in
    (select id from sources where collection = %(collection)s))
"""


class _SqlRetriever:
    def __init__(self, database: Database) -> None:
        self._database = database

    def _ranked(
        self, sql: LiteralString, query: EmbeddedQuery, limit: int, **values: object
    ) -> list[Candidate]:
        given = {"collection": query.collection, "limit": limit, **values}
        with self._database.connection() as conn:
            rows = conn.execute(sql, given).fetchall()
        return [Candidate(chunk_id=row["id"], rank=rank) for rank, row in enumerate(rows, 1)]


class VectorRetriever(_SqlRetriever):
    """Nearest in meaning. An exact scan: at this size it is fast and misses nothing."""

    name = "vector"

    def retrieve(self, query: EmbeddedQuery, limit: int) -> list[Candidate]:
        return self._ranked(
            f"select c.id from chunks c where {_IN_COLLECTION} "
            "order by c.embedding <=> %(vector)s::vector, c.id limit %(limit)s",
            query,
            limit,
            vector=vector_literal(query.vector),
        )


class KeywordRetriever(_SqlRetriever):
    """Any word of the question counts. Postgres's own question parser wants all of them,
    which misses good passages that use one word less."""

    name = "keyword"

    def retrieve(self, query: EmbeddedQuery, limit: int) -> list[Candidate]:
        return self._ranked(
            "with q as (select replace(plainto_tsquery('english', %(text)s)::text, "
            "' & ', ' | ')::tsquery as words) "
            "select c.id from chunks c, q "
            f"where c.search_vector @@ q.words and {_IN_COLLECTION} "
            "order by ts_rank_cd(c.search_vector, q.words, 1) desc, c.id limit %(limit)s",
            query,
            limit,
            text=query.text,
        )


class IdentifierRetriever(_SqlRetriever):
    """Exact names such as `log.retention.ms`, when the question contains one."""

    name = "identifier"

    def retrieve(self, query: EmbeddedQuery, limit: int) -> list[Candidate]:
        if not query.identifiers:
            return []
        return self._ranked(
            "select c.id from chunks c "
            f"where c.identifiers && %(names)s::text[] and {_IN_COLLECTION} "
            "order by cardinality(array(select unnest(c.identifiers) "
            "intersect select unnest(%(names)s::text[]))) desc, "
            # Between equal matches, the passage with fewer other names is more about this one.
            "cardinality(c.identifiers), c.id limit %(limit)s",
            query,
            limit,
            names=sorted(query.identifiers),
        )
