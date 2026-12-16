import numpy as np

from rag.domain.chunk_rules import embed_sha256
from rag.infrastructure.postgres.pool import Database
from rag.infrastructure.postgres.vector_lookup import DatabaseLookup
from tests.integration.store import EMBEDDER, store


def test_finds_vectors_that_are_already_stored(database: Database) -> None:
    store(database, "a.md", "one", "two")
    store(database, "b.md", "one")
    known = embed_sha256("Title\n\none")
    found = DatabaseLookup(database).find([known, embed_sha256("unknown")])
    assert list(found) == [known]
    assert np.allclose(found[known], EMBEDDER.embed_query("Title\n\none"), atol=1e-6)


def test_nothing_asked_nothing_found(database: Database) -> None:
    assert DatabaseLookup(database).find([]) == {}
