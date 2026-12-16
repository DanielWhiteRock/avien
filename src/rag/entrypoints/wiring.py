"""The only place that knows which class stands behind each interface."""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import cached_property

import httpx

from rag.application.browse import BrowseSources
from rag.application.ingest import IngestSources
from rag.application.search import NoReranker, SearchKnowledge
from rag.application.vectors import ReusingEmbedder
from rag.domain.chunk_rules import SectionChunker
from rag.domain.fusion import ReciprocalRankFusion
from rag.domain.ports.ingestion import VectorLookup
from rag.domain.ports.search import Retriever
from rag.entrypoints.settings import Settings
from rag.infrastructure.embedding.onnx import OnnxEmbedder
from rag.infrastructure.embedding.seed_file import SeedFileLookup
from rag.infrastructure.embedding.token_counter import BgeTokenCounter
from rag.infrastructure.loaders.file import FileLoader, Root
from rag.infrastructure.loaders.text import TextLoader
from rag.infrastructure.loaders.url import UrlLoader, resolve_host
from rag.infrastructure.parsers.clean import clean
from rag.infrastructure.parsers.registry import build_parsers
from rag.infrastructure.postgres.index_meta import ensure_model
from rag.infrastructure.postgres.ledger import PostgresLedger
from rag.infrastructure.postgres.pool import Database
from rag.infrastructure.postgres.retrievers import (
    IdentifierRetriever,
    KeywordRetriever,
    VectorRetriever,
)
from rag.infrastructure.postgres.sources import PostgresSources
from rag.infrastructure.postgres.traces import PostgresTraces
from rag.infrastructure.postgres.vector_lookup import DatabaseLookup

DOCS_COLLECTION = "aiven-docs"


@dataclass
class Container:
    """Builds each part when it is first used: `rag health` does not load a model."""

    settings: Settings

    @cached_property
    def database(self) -> Database:
        return Database(self.settings.database_url)

    def close(self) -> None:
        if "database" in self.__dict__:
            self.database.close()

    @cached_property
    def embedder(self) -> OnnxEmbedder:
        return OnnxEmbedder(self.settings.model_dir, self.settings.embed_threads)

    @cached_property
    def sources(self) -> PostgresSources:
        return PostgresSources(self.database)

    @cached_property
    def ledger(self) -> PostgresLedger:
        return PostgresLedger(self.database)

    @cached_property
    def files(self) -> FileLoader:
        return FileLoader(
            docs=Root("", self.settings.docs_dir, DOCS_COLLECTION, frozenset({".md", ".rst"})),
            inbox=Root("inbox/", self.settings.inbox_dir),
            host_inbox=self.settings.host_inbox_path,
            max_bytes=self.settings.max_document_bytes,
        )

    @cached_property
    def browse(self) -> BrowseSources:
        return BrowseSources(self.sources)

    @cached_property
    def traces(self) -> PostgresTraces:
        return PostgresTraces(self.database)

    @cached_property
    def search(self) -> SearchKnowledge:
        ensure_model(self.database, self.embedder.model)
        retrievers: list[Retriever] = [
            VectorRetriever(self.database),
            KeywordRetriever(self.database),
            IdentifierRetriever(self.database),
        ]
        return SearchKnowledge(
            embedder=self.embedder,
            retrievers=retrievers,
            # Measured: see "Decisions the evaluation made" in docs/design/09.
            fusion=ReciprocalRankFusion(weights={"keyword": 0.3}),
            reranker=NoReranker(),
            passages=self.sources,
            traces=self.traces,
            weak_below=self.settings.weak_below,
            candidates=self.settings.search_candidates,
        )

    def seed(self) -> SeedFileLookup:
        return SeedFileLookup(self.settings.seed_dir, self.embedder.model)

    def ingest(self, extra_lookups: Sequence[VectorLookup] = ()) -> IngestSources:
        ensure_model(self.database, self.embedder.model)
        web = httpx.Client(timeout=20, trust_env=False)
        return IngestSources(
            loaders=[
                TextLoader(),
                self.files,
                UrlLoader(web, resolve_host, self.settings.max_document_bytes),
            ],
            parsers=build_parsers(self.files.read_text),
            chunker=SectionChunker(
                BgeTokenCounter(self.settings.model_dir / "tokenizer.json"), clean
            ),
            embedder=ReusingEmbedder(
                self.embedder, [*extra_lookups, DatabaseLookup(self.database)]
            ),
            writer=self.sources,
            ledger=self.ledger,
        )
