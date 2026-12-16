"""Embed only what was never embedded before."""

from collections.abc import Sequence
from dataclasses import dataclass

from rag.domain.chunk_rules import embed_sha256
from rag.domain.ports.ingestion import Embedder, VectorLookup
from rag.domain.types import Vector


@dataclass(frozen=True)
class Embedded:
    vectors: list[Vector]
    hashes: list[str]
    reused: int
    computed: int


class ReusingEmbedder:
    """Asks each lookup in turn, then the model for the rest."""

    def __init__(self, embedder: Embedder, lookups: Sequence[VectorLookup]) -> None:
        self._embedder = embedder
        self._lookups = lookups

    def embed(self, texts: Sequence[str]) -> Embedded:
        hashes = [embed_sha256(text) for text in texts]
        missing = dict(zip(hashes, texts, strict=True))
        known: dict[str, Vector] = {}
        for lookup in self._lookups:
            found = lookup.find(list(missing)) if missing else {}
            known |= found
            missing = {key: text for key, text in missing.items() if key not in found}
        computed = self._embedder.embed_passages(list(missing.values())) if missing else []
        known |= dict(zip(missing, computed, strict=True))
        return Embedded(
            vectors=[known[key] for key in hashes],
            hashes=hashes,
            reused=sum(key not in missing for key in hashes),
            computed=len(missing),
        )
