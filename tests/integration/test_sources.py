from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
import pytest

from rag.domain.errors import DatabaseUnavailable, ModelMismatch
from rag.domain.ingest_types import LedgerEntry
from rag.domain.types import EmbeddingModel
from rag.infrastructure.postgres.index_meta import ensure_model
from rag.infrastructure.postgres.pool import Database
from rag.infrastructure.postgres.sources import PostgresSources
from tests.integration.store import EMBEDDER, chunks, source, start_run, store


def contents(db: psycopg.Connection, uri: str) -> list[str]:
    rows = db.execute(
        "select c.content from chunks c join sources s on s.id = c.source_id "
        "where s.uri = %s order by c.ordinal",
        [uri],
    )
    return [row[0] for row in rows]


def test_replace_swaps_all_chunks_and_marks_the_file(
    database: Database, db: psycopg.Connection
) -> None:
    store(database, "a.md", "old one", "old two", "old three")
    run_id = start_run(database, "a.md")
    PostgresSources(database).replace(
        source("a.md"), chunks("new"), LedgerEntry(run_id=run_id, uri="a.md")
    )
    assert contents(db, "a.md") == ["new"]
    row = db.execute(
        "select status, source_id from ingest_files where ingest_run_id = %s", [run_id]
    )
    status, source_id = row.fetchone() or ("", None)
    assert status == "indexed"
    assert db.execute("select id, chunk_count from sources").fetchall() == [(source_id, 1)]


def test_failed_replace_leaves_old_chunks_and_a_pending_row(
    database: Database, db: psycopg.Connection
) -> None:
    store(database, "a.md", "old")
    run_id = start_run(database, "a.md")
    same_ordinal_twice = chunks("new") + chunks("again")
    with pytest.raises(psycopg.errors.UniqueViolation):
        PostgresSources(database).replace(
            source("a.md"), same_ordinal_twice, LedgerEntry(run_id=run_id, uri="a.md")
        )
    assert contents(db, "a.md") == ["old"]
    rows = db.execute("select status from ingest_files where ingest_run_id = %s", [run_id])
    assert rows.fetchall() == [("pending",)]


def test_two_writers_of_one_uri_do_not_interleave(
    database: Database, db: psycopg.Connection
) -> None:
    run_id = start_run(database, "a.md")
    sources = PostgresSources(database)

    def write(version: int) -> None:
        texts = [f"v{version} part {part}" for part in range(20)]
        sources.replace(source("a.md"), chunks(*texts), LedgerEntry(run_id=run_id, uri="a.md"))

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(write, range(8)))
    found = contents(db, "a.md")
    assert len(found) == 20
    assert len({text.split()[0] for text in found}) == 1


def test_is_current_needs_the_same_text_and_chunker(database: Database) -> None:
    store(database, "a.md", "x", content_sha256="abc", chunker_version=1)
    sources = PostgresSources(database)
    assert sources.is_current("a.md", "abc", 1)
    assert not sources.is_current("a.md", "other", 1)
    assert not sources.is_current("a.md", "abc", 2)
    assert not sources.is_current("b.md", "abc", 1)


def test_delete_removes_the_source_and_its_chunks(
    database: Database, db: psycopg.Connection
) -> None:
    store(database, "a.md", "x")
    sources = PostgresSources(database)
    assert sources.delete("a.md")
    assert not sources.delete("a.md")
    assert db.execute("select count(*) from chunks").fetchone() == (0,)


def test_list_is_paged_with_totals_per_collection(database: Database) -> None:
    for name in ("c", "a", "b"):
        store(database, f"docs/{name}.rst", "x", collection="aiven-docs")
    store(database, "inbox/n.md", "x", "y")
    sources = PostgresSources(database)
    first = sources.list(None, "", 3, None)
    assert [item.uri for item in first.items] == ["docs/a.rst", "docs/b.rst", "docs/c.rst"]
    assert first.totals == {"aiven-docs": 3, "user": 1}
    second = sources.list(None, "", 3, first.next_cursor)
    assert [(item.uri, item.chunk_count) for item in second.items] == [("inbox/n.md", 2)]
    assert second.next_cursor is None


def test_list_filters_by_collection_and_literal_prefix(database: Database) -> None:
    for uri in ("docs/a_b.md", "docs/axb.md", "inbox/n.md"):
        store(database, uri, "x", collection="user" if uri.startswith("inbox") else "aiven-docs")
    sources = PostgresSources(database)
    assert [item.uri for item in sources.list("user", "", 9, None).items] == ["inbox/n.md"]
    assert [item.uri for item in sources.list(None, "docs/a_", 9, None).items] == ["docs/a_b.md"]


def test_get_and_chunk_span(database: Database, db: psycopg.Connection) -> None:
    store(database, "a.md", "one", "two", content="one two", public_url="https://x.io/a")
    sources = PostgresSources(database)
    document = sources.get("a.md")
    assert document is not None
    assert (document.content, document.public_url) == ("one two", "https://x.io/a")
    assert sources.get("missing.md") is None
    row = db.execute("select id from chunks where ordinal = 1").fetchone()
    assert row is not None
    assert sources.chunk_span("a.md", row[0]) == (4, 7)
    assert sources.chunk_span("b.md", row[0]) is None


def test_load_gives_the_similarity_to_the_query(database: Database, db: psycopg.Connection) -> None:
    store(database, "a.md", "kafka retention", "mysql backup")
    ids = [row[0] for row in db.execute("select id from chunks order by ordinal")]
    found = PostgresSources(database).load([*ids, uuid4()], EMBEDDER.embed_query("kafka retention"))
    assert set(found) == set(ids)
    assert found[ids[0]].similarity > found[ids[1]].similarity
    assert found[ids[0]].content == "kafka retention"


def test_names_are_indexed_whole_and_in_parts(database: Database, db: psycopg.Connection) -> None:
    store(database, "a.md", "Set log.retention.ms now")
    for query in ("log.retention.ms", "retention"):
        row = db.execute(
            "select count(*) from chunks where search_vector @@ plainto_tsquery('english', %s)",
            [query],
        ).fetchone()
        assert row == (1,), query


def test_other_embedding_model_is_refused(database: Database) -> None:
    ensure_model(database, EMBEDDER.model)
    ensure_model(database, EMBEDDER.model)
    other = EmbeddingModel(name="other", revision="1", dimension=384)
    with pytest.raises(ModelMismatch, match="rag reindex"):
        ensure_model(database, other)


def test_unreachable_database_has_a_helpful_message() -> None:
    with (
        Database("postgresql://x:x@127.0.0.1:1/x", timeout=0.5) as database,
        pytest.raises(DatabaseUnavailable, match="docker compose up -d"),
    ):
        PostgresSources(database).get("a.md")
