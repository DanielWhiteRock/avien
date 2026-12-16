"""Short ways to put documents into a test database."""

from uuid import UUID

from rag.domain.chunk_rules import embed_sha256
from rag.domain.identifiers import extract_identifiers
from rag.domain.ingest_types import IngestOrigin, LedgerEntry, SourceRecord
from rag.domain.types import Chunk, EmbeddedChunk, MediaType, SourceKind
from rag.infrastructure.postgres.ledger import PostgresLedger
from rag.infrastructure.postgres.pool import Database
from rag.infrastructure.postgres.sources import PostgresSources
from tests.fakes import HashEmbedder

EMBEDDER = HashEmbedder()


def source(uri: str, collection: str = "user", **changes: object) -> SourceRecord:
    fields: dict[str, object] = {
        "uri": uri, "kind": SourceKind.FILE, "collection": collection, "title": uri,
        "public_url": None, "media_type": MediaType.MARKDOWN, "content": "content",
        "content_sha256": "sha", "chunker_version": 1, "uncovered_chars": 0,
    }  # fmt: skip
    return SourceRecord.model_validate(fields | changes)


def chunks(*texts: str, heading: str = "Title") -> list[EmbeddedChunk]:
    made = []
    position = 0
    for ordinal, text in enumerate(texts):
        embed_text = f"{heading}\n\n{text}"
        chunk = Chunk(
            ordinal=ordinal, heading_path=(heading,), origin_path="p", content=text,
            char_start=position, char_end=position + len(text), embed_text=embed_text,
            token_count=len(text.split()), identifiers=extract_identifiers(embed_text),
        )  # fmt: skip
        position += len(text) + 1
        (vector,) = EMBEDDER.embed_passages([embed_text])
        made.append(
            EmbeddedChunk(chunk=chunk, vector=vector, embed_sha256=embed_sha256(embed_text))
        )
    return made


def start_run(database: Database, *uris: str, target: str = "t") -> UUID:
    return PostgresLedger(database).open_run(IngestOrigin.CLI, target, uris)


def store(database: Database, uri: str, *texts: str, **changes: object) -> None:
    run_id = start_run(database, uri, target=f"store {uri}")
    record = source(uri, **changes)  # type: ignore[arg-type]
    PostgresSources(database).replace(record, chunks(*texts), LedgerEntry(run_id=run_id, uri=uri))
