"""Small stand-ins that keep every promise of the port they replace."""

import hashlib
import re
from collections.abc import Sequence

import numpy as np

from rag.domain.types import EmbeddingModel, Vector


class HashEmbedder:
    """Texts that share words get similar vectors, without a model."""

    def __init__(self, dimension: int = 768) -> None:
        self.model = EmbeddingModel(name="hash", revision="1", dimension=dimension)
        self.embedded: list[str] = []

    def embed_passages(self, texts: Sequence[str]) -> list[Vector]:
        self.embedded.extend(texts)
        return [self._vector(text) for text in texts]

    def embed_query(self, text: str) -> Vector:
        return self._vector(text)

    def _vector(self, text: str) -> Vector:
        total = np.full(self.model.dimension, 1e-6)
        for word in re.findall(r"\w+", text.lower()):
            seed = int.from_bytes(hashlib.sha256(word.encode()).digest()[:8], "big")
            total += np.random.default_rng(seed).standard_normal(self.model.dimension)
        return tuple(float(x) for x in total / np.linalg.norm(total))
