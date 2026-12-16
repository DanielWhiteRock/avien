"""A person's own documents must be found among thousands of passages of Aiven's docs."""

from collections.abc import Iterator
from pathlib import Path
from shutil import copy

import pytest

from rag.domain.ingest_types import IngestOrigin, IngestTarget
from rag.domain.metrics import found_in
from rag.domain.search_types import SearchOrigin, SearchQuery
from rag.entrypoints.settings import Settings
from rag.entrypoints.wiring import Container
from tests.conftest import empty

ROOT = Path(__file__).parents[2]
FOREIGN = ROOT / "tests/fixtures/foreign"
UV, SHELVE, NIST = "uv-cache.md", "python-shelve.html", "nist-sp800-145.pdf"
QUESTIONS = [
    (UV, "Can I run two uv commands at the same time?", "safe to run multiple uv commands"),
    (
        UV,
        "How do I make uv rebuild my project when an environment variable changes?",
        '{ env = "MY_ENV_VAR" }',
    ),
    (UV, "Which command deletes only the cache entries nobody uses?", "uv cache prune"),
    (SHELVE, "Is it safe to open a shelf file that I got from a stranger?", "untrusted source"),
    (
        SHELVE,
        "Why are my changes to a list inside a Python shelf not saved?",
        "written *only* when assigned to the shelf",
    ),
    (
        SHELVE,
        "Can several programs write to the same shelf at once?",
        "does not support *concurrent* read/write access",
    ),
    (
        NIST,
        "How many essential characteristics does NIST say cloud computing has?",
        "five essential characteristics",
    ),
    (NIST, "What is the difference between a community cloud and a public one?", "Community cloud"),
    (NIST, "With SaaS, who looks after the operating system?", "does not manage or control"),
]


@pytest.fixture(scope="module")
def container(
    migrated_url: str, model_dir: Path, corpus_dir: Path, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[Container]:
    """The server as it is shipped: all of Aiven's docs, the real model and the seed file."""
    tmp_path = tmp_path_factory.mktemp("inbox")
    empty(migrated_url)
    for name in (UV, SHELVE, NIST):
        copy(FOREIGN / name, tmp_path)
    settings = Settings(
        database_url=migrated_url,
        docs_dir=corpus_dir.resolve(),
        inbox_dir=tmp_path,
        model_dir=model_dir,
        seed_dir=ROOT / "seeds/embeddings",
    )
    container = Container(settings)
    docs = container.ingest([container.seed()]).run(
        IngestTarget(path=str(settings.docs_dir)), IngestOrigin.SETUP
    )
    assert docs.embeddings_computed == 0
    own = container.ingest().run(IngestTarget(path="inbox"), IngestOrigin.MCP)
    assert own.failures == {}
    yield container
    container.close()


@pytest.mark.parametrize(
    ("name", "page"),
    [
        (
            "pg.idle_in_transaction_session_timeout",
            "docs/products/postgresql/reference/advanced-params.rst",
        ),
        ("TopicAuthorizationFailedError", "docs/products/kafka/howto/prevent-full-disks.rst"),
        ("binlog_retention_period", "docs/products/mysql/reference/advanced-params.rst"),
    ],
)
def test_an_exact_name_alone_finds_its_page_first(
    container: Container, name: str, page: str
) -> None:
    """Vector search alone misses the first two."""
    query = SearchQuery(text=name, top_k=1, origin=SearchOrigin.EVAL)
    (first,) = container.search.run(query).passages
    assert first.source_uri == page


def test_every_question_is_answered_from_the_right_document(container: Container) -> None:
    ranks = {}
    for name, question, quote in QUESTIONS:
        query = SearchQuery(text=question, top_k=8, origin=SearchOrigin.EVAL)
        passages = container.search.run(query).passages
        ranks[question] = next(
            (
                passage.rank
                for passage in passages
                if passage.source_uri == f"inbox/{name}" and found_in(quote, passage.content)
            ),
            None,
        )
    print(ranks)
    assert None not in ranks.values(), ranks
