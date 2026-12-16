"""The schema protects its own invariants, whatever the application does."""

from uuid import UUID, uuid4

import psycopg
import pytest

from rag.infrastructure.postgres.migrate import migrate

TABLES = {
    "sources", "chunks", "index_meta", "ingest_runs", "ingest_files",
    "searches", "search_results", "alembic_version",
}  # fmt: skip
VECTOR = "[" + ",".join(["0"] * 383 + ["1"]) + "]"


def add_source(db: psycopg.Connection, uri: str = "a.md") -> UUID:
    source_id = uuid4()
    db.execute(
        "insert into sources (id, uri, kind, collection, title, media_type, content,"
        " content_sha256, chunker_version, chunk_count)"
        " values (%s, %s, 'file', 'user', 'A', 'markdown', 'hello', 'h', 1, 1)",
        (source_id, uri),
    )
    return source_id


def add_chunk(db: psycopg.Connection, source_id: UUID, start: int = 0, end: int = 5) -> UUID:
    chunk_id = uuid4()
    db.execute(
        "insert into chunks (id, source_id, ordinal, origin_path, heading_path, char_start,"
        " char_end, content, token_count, embed_sha256, embedding, identifiers, keyword_text)"
        " values (%s, %s, 0, 'a.md', '{A}', %s, %s, 'hello', 1, 'h', %s, '{}', 'hello')",
        (chunk_id, source_id, start, end, VECTOR),
    )
    return chunk_id


def test_all_seven_tables_exist(db: psycopg.Connection) -> None:
    rows = db.execute("select tablename from pg_tables where schemaname = 'public'").fetchall()
    assert {name for (name,) in rows} == TABLES


def test_migrating_twice_is_harmless(database_url: str) -> None:
    migrate(database_url)


def test_chunk_rejects_inverted_offsets(db: psycopg.Connection) -> None:
    source_id = add_source(db)
    with pytest.raises(psycopg.errors.CheckViolation):
        add_chunk(db, source_id, start=5, end=5)


def test_source_uri_is_unique(db: psycopg.Connection) -> None:
    add_source(db)
    with pytest.raises(psycopg.errors.UniqueViolation):
        add_source(db)


def test_unknown_status_is_rejected(db: psycopg.Connection) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute(
            "insert into ingest_runs (id, origin, target, status) values (%s, 'cli', 't', 'done')",
            (uuid4(),),
        )


def test_deleting_a_source_deletes_chunks_but_keeps_the_trace(db: psycopg.Connection) -> None:
    source_id = add_source(db)
    chunk_id = add_chunk(db, source_id)
    search_id = uuid4()
    db.execute(
        "insert into searches (id, origin, query, top_k, config, timings_ms)"
        " values (%s, 'cli', 'q', 8, '{}', '{}')",
        (search_id,),
    )
    db.execute(
        "insert into search_results (id, search_id, rank, chunk_id, source_uri, heading_path,"
        " char_start, char_end, score, similarity, ranks)"
        " values (%s, %s, 1, %s, 'a.md', '{A}', 0, 5, 0.1, 0.9, '{}')",
        (uuid4(), search_id, chunk_id),
    )
    db.execute("delete from sources where id = %s", (source_id,))
    assert db.execute("select count(*) from chunks").fetchone() == (0,)
    assert db.execute("select chunk_id, source_uri from search_results").fetchall() == [
        (None, "a.md")
    ]


def test_index_meta_holds_one_row(db: psycopg.Connection) -> None:
    insert = (
        "insert into index_meta (embedding_model, embedding_revision, embedding_dimension)"
        " values ('m', 'r', 384)"
    )
    db.execute(insert)
    with pytest.raises(psycopg.errors.UniqueViolation):
        db.execute(insert)


def test_keyword_index_is_filled_by_the_database(db: psycopg.Connection) -> None:
    add_chunk(db, add_source(db))
    row = db.execute("select search_vector @@ to_tsquery('english', 'hello') from chunks")
    assert row.fetchone() == (True,)
