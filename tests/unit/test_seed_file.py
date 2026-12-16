import json
import logging
from pathlib import Path

import numpy as np
import pytest

from rag.application.vectors import ReusingEmbedder
from rag.domain.chunk_rules import embed_sha256
from rag.domain.types import EmbeddingModel
from rag.infrastructure.embedding.seed_file import SeedFileLookup, write_seed
from tests.fakes import HashEmbedder

EMBEDDER = HashEmbedder()
TEXTS = ["kafka topics", "mysql backups"]
HASHES = [embed_sha256(text) for text in TEXTS]


@pytest.fixture
def seed(tmp_path: Path) -> Path:
    vectors = EMBEDDER.embed_passages(TEXTS)
    write_seed(tmp_path, EMBEDDER.model, dict(zip(HASHES, vectors, strict=True)), {"docs": "abc"})
    return tmp_path


def test_round_trip_keeps_direction_and_length(seed: Path) -> None:
    found = SeedFileLookup(seed, EMBEDDER.model).find([*HASHES, "0" * 64])
    assert set(found) == set(HASHES)
    vector = np.array(found[HASHES[0]])
    assert np.linalg.norm(vector) == pytest.approx(1, abs=1e-6)
    assert np.dot(vector, EMBEDDER.embed_query(TEXTS[0])) > 0.99999


def test_manifest_says_what_it_is(seed: Path) -> None:
    manifest = json.loads((seed / "manifest.json").read_text())
    assert (manifest["model"], manifest["count"], manifest["docs"]) == ("hash", 2, "abc")


def test_writing_again_gives_the_same_file(seed: Path, tmp_path: Path) -> None:
    first = (seed / "vectors.npz").read_bytes()
    reversed_order = dict(zip(HASHES[::-1], EMBEDDER.embed_passages(TEXTS[::-1]), strict=True))
    write_seed(tmp_path, EMBEDDER.model, reversed_order, {"docs": "abc"})
    assert (tmp_path / "vectors.npz").read_bytes() == first


def test_seed_miss_is_computed(seed: Path) -> None:
    embedder = HashEmbedder()
    reusing = ReusingEmbedder(embedder, [SeedFileLookup(seed, embedder.model)])
    result = reusing.embed([*TEXTS, "new text"])
    assert (result.reused, result.computed) == (2, 1)
    assert embedder.embedded == ["new text"]
    assert len(result.vectors) == 3


def test_same_new_text_twice_is_computed_once() -> None:
    embedder = HashEmbedder()
    result = ReusingEmbedder(embedder, []).embed(["same", "same"])
    assert embedder.embedded == ["same"]
    assert result.vectors[0] == result.vectors[1]


def damage_vectors(folder: Path) -> None:
    (folder / "vectors.npz").write_bytes(b"PK broken")


def remove_vectors(folder: Path) -> None:
    (folder / "vectors.npz").unlink()


def break_manifest(folder: Path) -> None:
    (folder / "manifest.json").write_text("{")


@pytest.mark.parametrize("damage", [damage_vectors, remove_vectors, break_manifest])
def test_damaged_seed_warns_and_finds_nothing(
    damage: object, seed: Path, caplog: pytest.LogCaptureFixture
) -> None:
    assert callable(damage)
    damage(seed)
    with caplog.at_level(logging.WARNING):
        lookup = SeedFileLookup(seed, EMBEDDER.model)
        assert lookup.find(HASHES) == {}
        assert lookup.find(HASHES) == {}
    assert len(caplog.records) == 1


def test_seed_of_another_model_is_ignored(seed: Path) -> None:
    other = EmbeddingModel(name="hash", revision="2", dimension=768)
    assert SeedFileLookup(seed, other).find(HASHES) == {}
