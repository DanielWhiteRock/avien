"""What every retriever promises, and what each is good at."""

from collections.abc import Callable

import pytest

from rag.domain.identifiers import extract_identifiers
from rag.domain.ports.search import Retriever
from rag.domain.search_types import EmbeddedQuery
from rag.infrastructure.postgres.pool import Database
from rag.infrastructure.postgres.retrievers import (
    IdentifierRetriever,
    KeywordRetriever,
    VectorRetriever,
)
from tests.integration.store import EMBEDDER, store

ALL: list[Callable[[Database], Retriever]] = [
    VectorRetriever,
    KeywordRetriever,
    IdentifierRetriever,
]
each_retriever = pytest.mark.parametrize("create", ALL)


@pytest.fixture
def index(database: Database) -> Database:
    store(database, "mysql.md", "max_connections defaults to 75 per GB of memory")
    store(database, "kafka.md", "log.retention.ms says how long events are kept")
    store(database, "own.md", "max_connections in my notes", collection="user")
    store(database, "docs.md", "max_connections in the docs", collection="aiven-docs")
    return database


def query(text: str, collection: str | None = None) -> EmbeddedQuery:
    return EmbeddedQuery(
        text=text, vector=EMBEDDER.embed_query(text),
        identifiers=extract_identifiers(text), collection=collection,
    )  # fmt: skip


def found(database: Database, retriever: Retriever, wanted: EmbeddedQuery) -> list[str]:
    ids = [item.chunk_id for item in retriever.retrieve(wanted, 10)]
    with database.connection() as conn:
        rows = conn.execute(
            "select c.id, s.uri from chunks c join sources s on s.id = c.source_id"
        ).fetchall()
    names = {row["id"]: row["uri"] for row in rows}
    return [names[item] for item in ids]


@each_retriever
def test_ranks_count_from_one_and_stop_at_the_limit(
    create: Callable[[Database], Retriever], index: Database
) -> None:
    candidates = create(index).retrieve(query("max_connections"), 2)
    assert [item.rank for item in candidates] == [1, 2]


@each_retriever
def test_collection_filter(create: Callable[[Database], Retriever], index: Database) -> None:
    assert found(index, create(index), query("max_connections", "aiven-docs")) == ["docs.md"]


@each_retriever
@pytest.mark.parametrize(
    "text", ["'; drop table chunks; --", "a & | ! b", "???", "דוקר", "\\", "%"]
)
def test_odd_queries_do_not_fail(
    create: Callable[[Database], Retriever], text: str, index: Database
) -> None:
    create(index).retrieve(query(text), 5)


@each_retriever
def test_empty_index(create: Callable[[Database], Retriever], database: Database) -> None:
    assert create(database).retrieve(query("max_connections"), 5) == []


def test_keyword_search_matches_a_natural_question(index: Database) -> None:
    question = "What is the maximum number of connections allowed by default for MySQL?"
    assert "mysql.md" in found(index, KeywordRetriever(index), query(question))


def test_dotted_name_is_found_by_its_words(index: Database) -> None:
    assert found(index, KeywordRetriever(index), query("log retention"))[0] == "kafka.md"


def test_vector_search_orders_by_meaning(index: Database) -> None:
    hits = found(index, VectorRetriever(index), query("how long events are kept"))
    assert hits[0] == "kafka.md"


def test_identifier_retriever_finds_exact_names_only(index: Database) -> None:
    retriever = IdentifierRetriever(index)
    assert found(index, retriever, query("what is log.retention.ms")) == ["kafka.md"]
    assert found(index, retriever, query("how many connections")) == []


def test_a_rare_word_counts_more_than_common_ones(database: Database) -> None:
    for number in range(20):
        store(database, f"common{number}.md", "create the service, create the service, then use it")
    store(database, "rare.md", "A savepoint is kept for a while and can be restored later on")
    hits = found(database, KeywordRetriever(database), query("create a service from a savepoint"))
    assert hits[0] == "rare.md"


@pytest.mark.parametrize("text", ["it's", "C:\\temp\\x", "a'b\\'c", "/etc/hosts"])
def test_words_with_quotes_and_backslashes(database: Database, text: str) -> None:
    store(database, "a.md", f"notes {text} here")
    assert found(database, KeywordRetriever(database), query(f"notes {text}")) == ["a.md"]
