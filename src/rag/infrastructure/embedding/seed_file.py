"""Vectors computed in advance and shipped with the code, so the first start is quick.

The key is the hash of the embedded text: an outdated file can miss, but never be wrong.
"""

import json
import logging
from collections.abc import Mapping, Sequence
from functools import cached_property
from pathlib import Path

import numpy as np

from rag.domain.types import EmbeddingModel, Vector

log = logging.getLogger(__name__)
_VECTORS = "vectors.npz"
_MANIFEST = "manifest.json"


def write_seed(
    folder: Path, model: EmbeddingModel, vectors: Mapping[str, Vector], about: Mapping[str, object]
) -> None:
    """Sorted and without dates: the same vectors always give the same file."""
    folder.mkdir(parents=True, exist_ok=True)
    keys = sorted(vectors)
    np.savez(
        folder / _VECTORS,
        hashes=np.array([bytes.fromhex(key) for key in keys], dtype="V32"),
        vectors=np.array([vectors[key] for key in keys], dtype=np.float16),
    )
    manifest = {
        "model": model.name,
        "revision": model.revision,
        "dimension": model.dimension,
        "count": len(keys),
        **about,
    }
    (folder / _MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n")


class SeedFileLookup:
    def __init__(self, folder: Path, model: EmbeddingModel) -> None:
        self._folder = folder
        self._model = model

    def find(self, hashes: Sequence[str]) -> dict[str, Vector]:
        rows, vectors = self._data
        found = {}
        for key in hashes:
            row = rows.get(key)
            if row is not None:
                # Half precision shortens a vector slightly; make its length 1 again.
                vector = vectors[row].astype(np.float32)
                found[key] = tuple((vector / np.linalg.norm(vector)).tolist())
        return found

    @cached_property
    def _data(self) -> tuple[dict[str, int], np.ndarray]:
        nothing: tuple[dict[str, int], np.ndarray] = ({}, np.empty((0, 0)))
        try:
            manifest = json.loads((self._folder / _MANIFEST).read_text())
            if (manifest["model"], manifest["revision"]) != (
                self._model.name,
                self._model.revision,
            ):
                log.warning("seed file is for another model; computing embeddings instead")
                return nothing
            with np.load(self._folder / _VECTORS, allow_pickle=False) as data:
                hashes, vectors = data["hashes"], data["vectors"]
            if len(hashes) != len(vectors) or vectors.shape[1] != self._model.dimension:
                raise ValueError("unexpected shape")
            return {item.tobytes().hex(): row for row, item in enumerate(hashes)}, vectors
        except Exception as error:  # a damaged file can fail in many ways; none is fatal
            log.warning(
                "seed file not usable; computing embeddings instead", extra={"reason": str(error)}
            )
            return nothing
