from collections.abc import Sequence
from typing import Protocol

from rag.domain.ingest_types import IngestTarget
from rag.domain.types import (
    Chunk,
    EmbeddingModel,
    MediaType,
    ParsedDocument,
    RawDocument,
    Vector,
)


class SourceBatch(Protocol):
    """The documents behind one target. Listing them does not read them."""

    @property
    def uris(self) -> tuple[str, ...]: ...

    @property
    def folder(self) -> str | None:
        """Set for a folder: indexed documents whose name starts with this belong to it."""

    def load(self, uri: str) -> RawDocument: ...


class SourceLoader(Protocol):
    def supports(self, target: IngestTarget) -> bool: ...

    def open(self, target: IngestTarget) -> SourceBatch: ...


class DocumentParser(Protocol):
    @property
    def media_types(self) -> frozenset[MediaType]: ...

    def parse(self, document: RawDocument) -> ParsedDocument: ...


class TokenCounter(Protocol):
    def count(self, text: str) -> int: ...


class Chunker(Protocol):
    @property
    def version(self) -> int: ...

    def chunk(
        self, document: ParsedDocument, media_type: MediaType, uri: str
    ) -> tuple[Chunk, ...]: ...


class Embedder(Protocol):
    @property
    def model(self) -> EmbeddingModel: ...

    def embed_passages(self, texts: Sequence[str]) -> list[Vector]: ...

    def embed_query(self, text: str) -> Vector: ...


class VectorLookup(Protocol):
    """Vectors that are already known, by the hash of the text they were made from."""

    def find(self, hashes: Sequence[str]) -> dict[str, Vector]: ...
