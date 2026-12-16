"""The whole ingest path over a temporary docs folder and inbox; only the model is fake."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from rag.application.ingest import IngestSources
from rag.application.vectors import ReusingEmbedder
from rag.domain.chunk_rules import SectionChunker
from rag.domain.ingest_types import IngestOrigin, IngestSummary, IngestTarget
from rag.domain.ports.ingestion import Embedder, VectorLookup
from rag.infrastructure.loaders.file import FileLoader, Root
from rag.infrastructure.loaders.text import TextLoader
from rag.infrastructure.parsers.clean import clean
from rag.infrastructure.parsers.registry import build_parsers
from rag.infrastructure.postgres.ledger import PostgresLedger
from rag.infrastructure.postgres.pool import Database
from rag.infrastructure.postgres.sources import PostgresSources
from rag.infrastructure.postgres.vector_lookup import DatabaseLookup
from tests.fakes import HashEmbedder


class Words:
    def count(self, text: str) -> int:
        return len(re.findall(r"\w+|[^\w\s]", text))


@dataclass
class World:
    database: Database
    folder: Path
    embedder: Embedder

    @classmethod
    def create(cls, database: Database, folder: Path, embedder: Embedder | None = None) -> "World":
        for name in ("docs", "inbox"):
            (folder / name).mkdir(exist_ok=True)
        return cls(database, folder, embedder or HashEmbedder())

    @property
    def docs(self) -> str:
        return str(self.folder / "docs")

    def write(self, name: str, text: str) -> None:
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def files(self) -> FileLoader:
        repo = Root("", self.folder / "docs", "aiven-docs", frozenset({".md", ".rst"}))
        inbox = Root("inbox/", self.folder / "inbox")
        return FileLoader(repo, inbox, "/host/inbox", max_bytes=10_000)

    def ingest(
        self, target: IngestTarget | str, lookups: Sequence[VectorLookup] = (), version: int = 1
    ) -> IngestSummary:
        files = self.files()
        chunker = SectionChunker(Words(), clean)
        chunker.version = version
        sources = PostgresSources(self.database)
        use_case = IngestSources(
            loaders=[TextLoader(), files],
            parsers=build_parsers(files.read_text),
            chunker=chunker,
            embedder=ReusingEmbedder(self.embedder, [*lookups, DatabaseLookup(self.database)]),
            writer=sources,
            ledger=PostgresLedger(self.database),
        )
        wanted = IngestTarget(path=target) if isinstance(target, str) else target
        return use_case.run(wanted, IngestOrigin.CLI)

    def complete(self) -> bool:
        uris = self.files().open(IngestTarget(path=self.docs)).uris
        return PostgresLedger(self.database).completeness(self.docs, uris).complete
