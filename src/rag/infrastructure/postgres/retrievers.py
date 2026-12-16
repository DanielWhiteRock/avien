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
    """Any word of the question counts, and a rare word counts more than a common one.

    Postgres has neither: its question parser wants all words, and its ranking does not know
    that `savepoint` says more than `service`. So each word is scored alone and weighed by its
    rarity, as BM25 does.
    """

    name = "keyword"

    def retrieve(self, query: EmbeddedQuery, limit: int) -> list[Candidate]:
        return self._ranked(
            r"""
            with words as materialized (
                -- A lexeme as a query of one word, with its quotes and backslashes escaped.
                select ('''' || replace(replace(lexeme, '\', '\\'), '''', '''''') || '''')::tsquery
                    as word
                from unnest(to_tsvector('english', %(text)s))
            ), weighed as materialized (
                select word, ln(1 + (total - found + 0.5) / (found + 0.5)) as rarity
                from words,
                    lateral (select count(*) as found from chunks where search_vector @@ word) f,
                    (select count(*) as total from chunks) t
            )
            select c.id from weighed join chunks c on c.search_vector @@ word
            """
            f"where {_IN_COLLECTION} group by c.id "
            "order by sum(rarity * ts_rank(c.search_vector, word, 1)) desc, c.id limit %(limit)s",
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
