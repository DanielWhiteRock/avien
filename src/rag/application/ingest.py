"""Bring documents into the index, one file at a time, with a checklist that proves it."""

import hashlib
import logging
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from uuid import UUID

from rag.application.vectors import ReusingEmbedder
from rag.domain.coverage import uncovered_chars
from rag.domain.errors import DatabaseUnavailable, RagError, UnsupportedMedia
from rag.domain.ingest_types import (
    FileOutcome,
    FileStatus,
    IngestOrigin,
    IngestSummary,
    IngestTarget,
    LedgerEntry,
    SourceRecord,
)
from rag.domain.ports.ingestion import Chunker, DocumentParser, SourceBatch, SourceLoader
from rag.domain.ports.storage import IngestLedger, SourceWriter
from rag.domain.types import EmbeddedChunk, MediaType, ParsedDocument, RawDocument

log = logging.getLogger(__name__)
_NAMED_URIS = 20
_LOG_EVERY = 100


@dataclass
class _Totals:
    chunks: int = 0
    reused: int = 0
    computed: int = 0
    named: list[str] = field(default_factory=list)
    """Documents that are in the index after this run."""


def _content_hash(raw: RawDocument, parsed: ParsedDocument) -> str:
    """Changes whenever anything a reader or a search filter would see changes."""
    parts = (raw.collection, raw.media_type, raw.public_url or "", parsed.title, parsed.text)
    return hashlib.sha256("\x00".join(parts).encode()).hexdigest()


class IngestSources:
    def __init__(
        self,
        loaders: Sequence[SourceLoader],
        parsers: Mapping[MediaType, DocumentParser],
        chunker: Chunker,
        embedder: ReusingEmbedder,
        writer: SourceWriter,
        ledger: IngestLedger,
    ) -> None:
        self._loaders = loaders
        self._parsers = parsers
        self._chunker = chunker
        self._embedder = embedder
        self._writer = writer
        self._ledger = ledger

    def run(self, target: IngestTarget, origin: IngestOrigin) -> IngestSummary:
        loader = next(loader for loader in self._loaders if loader.supports(target))
        batch = loader.open(target)
        run_id = self._ledger.open_run(origin, target.label, batch.uris)
        log.info("ingest started", extra={"run_id": str(run_id), "files": len(batch.uris)})
        pages_of = self._find_includes(batch)
        totals = _Totals()
        done = 0
        while (uri := self._ledger.next_pending(run_id)) is not None:
            self._ingest_one(run_id, uri, batch, pages_of.get(uri, ()), totals)
            done += 1
            if done % _LOG_EVERY == 0:
                log.info("ingest progress", extra={"done": done, "files": len(batch.uris)})
        removed = self._ledger.vanished(run_id, batch.folder)
        for uri in removed:
            self._writer.delete(uri)
        counts = self._ledger.close(
            run_id, chunks=totals.chunks, reused=totals.reused, computed=totals.computed
        )
        summary = IngestSummary(
            run_id=run_id,
            by_status=counts,
            chunks_written=totals.chunks,
            embeddings_reused=totals.reused,
            embeddings_computed=totals.computed,
            failures=self._ledger.failures(run_id),
            removed=tuple(removed),
            uris=tuple(totals.named[:_NAMED_URIS]),
        )
        log.info("ingest finished", extra=summary.model_dump(mode="json", exclude={"uris"}))
        return summary

    def _find_includes(self, batch: SourceBatch) -> dict[str, tuple[str, ...]]:
        """Which files are shown inside other pages. They are not indexed a second time alone:
        `includes/config-kafka.rst` without its page does not even name Kafka."""
        if len(batch.uris) == 1:
            return {}
        pages_of: defaultdict[str, list[str]] = defaultdict(list)
        for uri in batch.uris:
            try:
                parsed = self._parse(batch.load(uri)) if uri.endswith(".rst") else None
            except RagError:
                continue  # reported when the file's own turn comes
            for included in parsed.included if parsed else ():
                pages_of[included].append(uri)
        return {uri: tuple(pages) for uri, pages in pages_of.items()}

    def _ingest_one(
        self, run_id: UUID, uri: str, batch: SourceBatch, pages: tuple[str, ...], totals: _Totals
    ) -> None:
        try:
            if pages:
                outcome = FileOutcome(status=FileStatus.MERGED, merged_into=pages)
                self._writer.delete(uri)
            else:
                outcome = self._index(run_id, uri, batch.load(uri), totals)
        except DatabaseUnavailable:
            raise
        except RagError as error:
            outcome = FileOutcome(status=FileStatus.FAILED, reason=str(error))
            log.warning("file failed", extra={"uri": uri, "reason": str(error)})
        except Exception as error:
            # One strange file must not stop the others; the log has the details.
            reason = f"unexpected {type(error).__name__}; see the server's log"
            outcome = FileOutcome(status=FileStatus.FAILED, reason=reason)
            log.exception("file failed unexpectedly", extra={"uri": uri})
        if outcome.status in (FileStatus.INDEXED, FileStatus.UNCHANGED):
            totals.named.append(uri)
        if outcome.status is not FileStatus.INDEXED:
            self._ledger.mark(run_id, uri, outcome)

    def _parse(self, raw: RawDocument) -> ParsedDocument:
        parser = self._parsers.get(raw.media_type)
        if parser is None:
            raise UnsupportedMedia(f"{raw.uri}: no parser for {raw.media_type}")
        return parser.parse(raw)

    def _index(self, run_id: UUID, uri: str, raw: RawDocument, totals: _Totals) -> FileOutcome:
        parsed = self._parse(raw)
        for warning in parsed.warnings:
            log.warning("parser warning", extra={"uri": uri, "warning": warning})
        content_hash = _content_hash(raw, parsed)
        if self._writer.is_current(uri, content_hash, self._chunker.version):
            return FileOutcome(status=FileStatus.UNCHANGED)
        chunks = self._chunker.chunk(parsed, raw.media_type, uri)
        if not chunks:
            self._writer.delete(uri)
            return FileOutcome(status=FileStatus.EMPTY, reason="no text besides headings")
        # Embedding is slow, so it happens before the database transaction starts.
        embedded = self._embedder.embed([chunk.embed_text for chunk in chunks])
        record = SourceRecord(
            uri=uri,
            kind=raw.kind,
            collection=raw.collection,
            title=parsed.title,
            public_url=raw.public_url,
            media_type=raw.media_type,
            content=parsed.text,
            content_sha256=content_hash,
            chunker_version=self._chunker.version,
            uncovered_chars=uncovered_chars(parsed, chunks),
        )
        items = [
            EmbeddedChunk(chunk=chunk, vector=vector, embed_sha256=key)
            for chunk, vector, key in zip(chunks, embedded.vectors, embedded.hashes, strict=True)
        ]
        self._writer.replace(record, items, LedgerEntry(run_id=run_id, uri=uri))
        totals.chunks += len(items)
        totals.reused += embedded.reused
        totals.computed += embedded.computed
        return FileOutcome(status=FileStatus.INDEXED)
