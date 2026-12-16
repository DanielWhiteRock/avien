"""What can be ingested, and the checklist that proves it was."""

from enum import StrEnum
from typing import Self
from uuid import UUID

from pydantic import model_validator

from rag.domain.types import FrozenModel, MediaType, SourceKind


class IngestOrigin(StrEnum):
    SETUP = "setup"
    MCP = "mcp"
    CLI = "cli"


class IngestTarget(FrozenModel):
    """Exactly one of text (with a name), path or url."""

    text: str | None = None
    name: str | None = None
    path: str | None = None
    url: str | None = None
    collection: str = "user"

    @model_validator(mode="after")
    def _one_target(self) -> Self:
        given = [value for value in (self.text, self.path, self.url) if value is not None]
        if len(given) != 1 or given[0] == "":
            raise ValueError("give exactly one of text, path or url")
        if self.text is not None:
            if not self.text.strip():
                raise ValueError("text is empty")
            if not (self.name or "").strip():
                raise ValueError("text needs a name, so that answers can cite it")
        return self

    @property
    def label(self) -> str:
        return self.path or self.url or f"text:{self.name}"


class FileStatus(StrEnum):
    PENDING = "pending"
    INDEXED = "indexed"
    UNCHANGED = "unchanged"
    MERGED = "merged"
    EMPTY = "empty"
    FAILED = "failed"


class FileOutcome(FrozenModel):
    """How one file ended, when no new source was written for it."""

    status: FileStatus
    reason: str | None = None
    merged_into: tuple[str, ...] = ()


class LedgerEntry(FrozenModel):
    """The checklist row to mark indexed together with the chunks."""

    run_id: UUID
    uri: str


class SourceRecord(FrozenModel):
    uri: str
    kind: SourceKind
    collection: str
    title: str
    public_url: str | None
    media_type: MediaType
    content: str
    content_sha256: str
    chunker_version: int
    uncovered_chars: int
    """Visible characters that reached no chunk; more than 0 is reported as a problem."""


class CompletenessReport(FrozenModel):
    files_scanned: int
    by_status: dict[FileStatus, int]
    problems: tuple[str, ...] = ()

    @property
    def complete(self) -> bool:
        return (
            not self.problems
            and not self.by_status.get(FileStatus.PENDING)
            and sum(self.by_status.values()) == self.files_scanned
        )


class IngestSummary(FrozenModel):
    run_id: UUID
    by_status: dict[FileStatus, int]
    chunks_written: int
    embeddings_reused: int
    embeddings_computed: int
    failures: dict[str, str]
    removed: tuple[str, ...] = ()
    """Sources of earlier runs whose file is gone, or is now part of another page."""
    uris: tuple[str, ...]
    """The first few sources of the run, so that a caller can name what it ingested."""
