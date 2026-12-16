"""Storage, split by who needs it: searching cannot write sources."""

from collections.abc import Mapping, Sequence
from typing import Protocol
from uuid import UUID

from rag.domain.ingest_types import (
    CompletenessReport,
    FileOutcome,
    FileStatus,
    IngestOrigin,
    LedgerEntry,
    SourceRecord,
)
from rag.domain.search_types import (
    PassageRecord,
    SearchQuery,
    SearchResult,
    SearchSummary,
    SearchTrace,
    SourceDocument,
    SourcePage,
)
from rag.domain.types import EmbeddedChunk, Vector


class SourceWriter(Protocol):
    def is_current(self, uri: str, content_sha256: str, chunker_version: int) -> bool: ...

    def replace(
        self, source: SourceRecord, chunks: Sequence[EmbeddedChunk], entry: LedgerEntry
    ) -> None:
        """Swap all chunks of a source and mark its checklist row, in one transaction."""

    def delete(self, uri: str) -> bool: ...


class SourceReader(Protocol):
    def list(
        self, collection: str | None, prefix: str, limit: int, cursor: str | None
    ) -> SourcePage: ...

    def get(self, uri: str) -> SourceDocument | None: ...

    def chunk_span(self, uri: str, chunk_id: UUID) -> tuple[int, int] | None: ...


class PassageReader(Protocol):
    def load(self, ids: Sequence[UUID], query_vector: Vector) -> Mapping[UUID, PassageRecord]: ...


class IngestLedger(Protocol):
    """The checklist: one row per file, written before any work starts."""

    def open_run(self, origin: IngestOrigin, target: str, uris: Sequence[str]) -> UUID:
        """Start a run, or resume the unfinished run of the same target."""

    def next_pending(self, run_id: UUID) -> str | None: ...

    def mark(self, run_id: UUID, uri: str, outcome: FileOutcome) -> None: ...

    def close(
        self, run_id: UUID, *, chunks: int, reused: int, computed: int
    ) -> dict[FileStatus, int]: ...

    def vanished(self, run_id: UUID, folder: str | None = None) -> list[str]:
        """Sources written by runs of the same target whose file is not in this run."""

    def failures(self, run_id: UUID) -> dict[str, str]: ...

    def completeness(self, target: str, on_disk: Sequence[str]) -> CompletenessReport: ...


class TraceWriter(Protocol):
    def save_search(
        self, query: SearchQuery, result: SearchResult, config: dict[str, object]
    ) -> None: ...


class TraceReader(Protocol):
    def searches(self, limit: int) -> list[SearchSummary]: ...

    def search(self, search_id: UUID) -> SearchTrace | None: ...

    def metrics(self) -> dict[str, object]: ...
