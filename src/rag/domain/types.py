"""Documents, sections and chunks."""

from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, model_validator

type Vector = tuple[float, ...]


class FrozenModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class SourceKind(StrEnum):
    FILE = "file"
    URL = "url"
    TEXT = "text"


class MediaType(StrEnum):
    RST = "rst"
    MARKDOWN = "markdown"
    HTML = "html"
    TEXT = "text"
    PDF = "pdf"


class EmbeddingModel(FrozenModel):
    name: str
    revision: str
    dimension: int


class RawDocument(FrozenModel):
    """What a loader returns: bytes and where they came from."""

    uri: str
    kind: SourceKind
    media_type: MediaType
    data: bytes
    collection: str
    public_url: str | None = None


class Section(FrozenModel):
    """Text under one heading. Offsets point into `ParsedDocument.text`."""

    heading_path: tuple[str, ...]
    char_start: int
    char_end: int
    origin_path: str


class ParsedDocument(FrozenModel):
    """A page as a reader sees it: includes and variables resolved."""

    title: str
    text: str
    sections: tuple[Section, ...]
    included: frozenset[str] = frozenset()
    warnings: tuple[str, ...] = ()


class Chunk(FrozenModel):
    ordinal: int
    heading_path: tuple[str, ...]
    origin_path: str
    char_start: int
    char_end: int
    content: str
    embed_text: str
    token_count: int
    identifiers: frozenset[str] = frozenset()

    @model_validator(mode="after")
    def _offsets_match(self) -> Self:
        if self.char_end - self.char_start != len(self.content):
            raise ValueError("offsets do not match the content")
        return self


class EmbeddedChunk(FrozenModel):
    chunk: Chunk
    vector: Vector
    embed_sha256: str
