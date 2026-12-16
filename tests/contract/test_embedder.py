"""What every embedder promises."""

from pathlib import Path

import numpy as np
import pytest

from rag.domain.ports.ingestion import Embedder
from rag.infrastructure.embedding.onnx import OnnxEmbedder
from tests.fakes import HashEmbedder

TEXTS = ["short", "a somewhat longer text " * 20, "max_connections", "", "z " * 900, "short"]


@pytest.fixture(scope="module", params=["hash", "onnx"])
def embedder(request: pytest.FixtureRequest) -> Embedder:
    if request.param == "hash":
        return HashEmbedder()
    folder: Path = request.getfixturevalue("model_dir")
    return OnnxEmbedder(folder, threads=4)


def test_vectors_have_length_one_and_the_declared_size(embedder: Embedder) -> None:
    found = np.array(embedder.embed_passages(TEXTS))
    assert found.shape == (len(TEXTS), embedder.model.dimension)
    assert np.allclose(np.linalg.norm(found, axis=1), 1, atol=1e-5)


def test_order_and_batching_do_not_change_a_vector(embedder: Embedder) -> None:
    together = embedder.embed_passages(TEXTS)
    for text, vector in zip(TEXTS, together, strict=True):
        (alone,) = embedder.embed_passages([text])
        assert np.allclose(alone, vector, atol=1e-4)


def test_nothing_in_nothing_out(embedder: Embedder) -> None:
    assert embedder.embed_passages([]) == []


def test_query_is_one_vector(embedder: Embedder) -> None:
    assert len(embedder.embed_query("how many connections")) == embedder.model.dimension
