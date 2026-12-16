"""Sources and their chunks."""

import re
from collections.abc import Sequence
from uuid import UUID, uuid4

from rag.domain.ingest_types import LedgerEntry, SourceRecord
from rag.domain.search_types import (
    PassageRecord,
    SourceDocument,
    SourcePage,
    SourceSummary,
)
from rag.domain.types import EmbeddedChunk, Vector
from rag.infrastructure.postgres.pool import Connection, Database, vector_literal

_UPSERT = """
insert into sources (
    id, uri, kind, collection, title, public_url, media_type, content, content_sha256,
    chunker_version, chunk_count, uncovered_chars, last_ingest_run_id
) values (
    %(id)s, %(uri)s, %(kind)s, %(collection)s, %(title)s, %(public_url)s, %(media_type)s,
    %(content)s, %(content_sha256)s, %(chunker_version)s, %(chunk_count)s,
    %(uncovered_chars)s, %(run_id)s
)
on conflict (uri) do update set
    kind = excluded.kind, collection = excluded.collection, title = excluded.title,
    public_url = excluded.public_url, media_type = excluded.media_type,
    content = excluded.content, content_sha256 = excluded.content_sha256,
    chunker_version = excluded.chunker_version, chunk_count = excluded.chunk_count,
    uncovered_chars = excluded.uncovered_chars,
    last_ingest_run_id = excluded.last_ingest_run_id, updated_at = now()
returning id
"""
_INSERT_CHUNK = """
insert into chunks (
    id, source_id, ordinal, origin_path, heading_path, char_start, char_end, content,
    token_count, embed_sha256, embedding, identifiers, keyword_text, heading_text
) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::vector, %s, %s, %s)
"""


def _keyword_texts(embedded: EmbeddedChunk) -> tuple[str, str]:
    """Headings and body for keyword search. Postgres keeps `log.retention.ms` as one word,
    so every name is added in parts too."""
    heading, _, body = embedded.chunk.embed_text.partition("\n\n")
    parts = " ".join(re.sub(r"[._-]+", " ", name) for name in sorted(embedded.chunk.identifiers))
    return heading, f"{body}\n{parts}"


def _insert_chunks(conn: Connection, source_id: UUID, chunks: Sequence[EmbeddedChunk]) -> None:
    rows = []
    for item in chunks:
        chunk = item.chunk
        heading_text, keyword_text = _keyword_texts(item)
        rows.append([
            uuid4(), source_id, chunk.ordinal, chunk.origin_path, list(chunk.heading_path),
            chunk.char_start, chunk.char_end, chunk.content, chunk.token_count,
            item.embed_sha256, vector_literal(item.vector), sorted(chunk.identifiers),
            keyword_text, heading_text,
        ])  # fmt: skip
    conn.cursor().executemany(_INSERT_CHUNK, rows)


class PostgresSources:
    def __init__(self, database: Database) -> None:
        self._database = database

    def is_current(self, uri: str, content_sha256: str, chunker_version: int) -> bool:
        with self._database.connection() as conn:
            row = conn.execute(
                "select 1 from sources "
                "where uri = %s and content_sha256 = %s and chunker_version = %s",
                [uri, content_sha256, chunker_version],
            ).fetchone()
        return row is not None

    def replace(
        self, source: SourceRecord, chunks: Sequence[EmbeddedChunk], entry: LedgerEntry
    ) -> None:
        values = source.model_dump() | {
            "id": uuid4(),
            "chunk_count": len(chunks),
            "run_id": entry.run_id,
        }
        with self._database.connection() as conn:
            # Two ingests of the same source wait for each other instead of mixing chunks.
            conn.execute("select pg_advisory_xact_lock(hashtextextended(%s, 0))", [source.uri])
            row = conn.execute(_UPSERT, values).fetchone()
            assert row is not None
            conn.execute("delete from chunks where source_id = %s", [row["id"]])
            _insert_chunks(conn, row["id"], chunks)
            conn.execute(
                "update ingest_files set status = 'indexed', source_id = %s, finished_at = now() "
                "where ingest_run_id = %s and uri = %s",
                [row["id"], entry.run_id, entry.uri],
            )

    def delete(self, uri: str) -> bool:
        with self._database.connection() as conn:
            return conn.execute("delete from sources where uri = %s", [uri]).rowcount > 0

    def list(
        self, collection: str | None, prefix: str, limit: int, cursor: str | None
    ) -> SourcePage:
        with self._database.connection() as conn:
            totals = conn.execute(
                "select collection, count(*) as n from sources group by 1 order by 1"
            ).fetchall()
            rows = conn.execute(
                "select uri, title, collection, media_type, chunk_count, updated_at from sources "
                "where (%(collection)s::text is null or collection = %(collection)s) "
                "and starts_with(uri, %(prefix)s) "
                "and (%(cursor)s::text is null or uri > %(cursor)s) "
                "order by uri limit %(limit)s",
                {
                    "collection": collection,
                    "prefix": prefix,
                    "cursor": cursor,
                    "limit": limit + 1,
                },
            ).fetchall()
        items = tuple(SourceSummary.model_validate(row) for row in rows[:limit])
        return SourcePage(
            totals={row["collection"]: row["n"] for row in totals},
            items=items,
            next_cursor=items[-1].uri if len(rows) > limit else None,
        )

    def get(self, uri: str) -> SourceDocument | None:
        with self._database.connection() as conn:
            row = conn.execute(
                "select uri, title, public_url, content from sources where uri = %s", [uri]
            ).fetchone()
        return SourceDocument.model_validate(row) if row else None

    def chunk_span(self, uri: str, chunk_id: UUID) -> tuple[int, int] | None:
        with self._database.connection() as conn:
            row = conn.execute(
                "select char_start, char_end from chunks c join sources s on s.id = c.source_id "
                "where s.uri = %s and c.id = %s",
                [uri, chunk_id],
            ).fetchone()
        return (row["char_start"], row["char_end"]) if row else None

    def load(self, ids: Sequence[UUID], query_vector: Vector) -> dict[UUID, PassageRecord]:
        with self._database.connection() as conn:
            rows = conn.execute(
                "select c.id as chunk_id, s.uri as source_uri, s.public_url, c.heading_path, "
                "c.content, c.char_start, c.char_end, "
                "1 - (c.embedding <=> %s::vector) as similarity "
                "from chunks c join sources s on s.id = c.source_id where c.id = any(%s)",
                [vector_literal(query_vector), list(ids)],
            ).fetchall()
        return {row["chunk_id"]: PassageRecord.model_validate(row) for row in rows}
