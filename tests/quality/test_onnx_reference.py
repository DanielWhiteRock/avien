"""Our ONNX code against vectors made by sentence-transformers with the same model."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import onnxruntime
import pytest

from rag.infrastructure.embedding.onnx import OnnxEmbedder

REFERENCE = json.loads((Path(__file__).parents[1] / "fixtures/reference_vectors.json").read_text())


@pytest.fixture(scope="module")
def embedder(model_dir: Path) -> OnnxEmbedder:
    return OnnxEmbedder(model_dir, threads=4)


@pytest.mark.parametrize("case", REFERENCE["passages"], ids=lambda case: case["text"][:20])
def test_passage(embedder: OnnxEmbedder, case: dict[str, object]) -> None:
    (found,) = embedder.embed_passages([str(case["text"])])
    assert float(np.dot(found, np.array(case["vector"]))) >= 0.9999


@pytest.mark.parametrize("case", REFERENCE["queries"], ids=lambda case: case["text"][:20])
def test_query(embedder: OnnxEmbedder, case: dict[str, object]) -> None:
    found = embedder.embed_query(str(case["text"]))
    assert float(np.dot(found, np.array(case["vector"]))) >= 0.9999


def test_simultaneous_first_calls_load_the_model_once(
    model_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    loads: list[str] = []
    real = onnxruntime.InferenceSession

    def counted(path: str, *args: object, **kwargs: object) -> object:
        loads.append(path)
        return real(path, *args, **kwargs)

    monkeypatch.setattr(onnxruntime, "InferenceSession", counted)
    embedder = OnnxEmbedder(model_dir, threads=1)
    assert loads == []  # creating it is free; the first use pays
    with ThreadPoolExecutor(4) as pool:
        found = list(pool.map(embedder.embed_query, ["same"] * 4))
    assert len(loads) == 1
    assert len(set(found)) == 1
