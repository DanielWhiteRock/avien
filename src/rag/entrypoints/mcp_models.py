"""What the tools return. The descriptions are read by Claude, so they say how to use a field."""

from uuid import UUID

from pydantic import BaseModel, Field

from rag.domain.ingest_types import FileStatus, IngestSummary
from rag.domain.search_types import Passage, SearchResult, SourcePage

_MAX_FAILURES = 20


class IngestReply(BaseModel):
    indexed: int = Field(description="Documents that are new or changed")
    unchanged: int = Field(description="Documents already in the index with the same content")
    merged: int = Field(description="Files shown as part of the pages that include them")
    empty: int = Field(description="Files without any text besides headings")
    failed: int
    removed: int = Field(description="Documents removed because their file is gone")
    chunks_written: int
    sources: list[str] = Field(description="Names to find the documents by; the first 20")
    failures: dict[str, str] = Field(description="Reason per failed file; the first 20")

    @classmethod
    def of(cls, summary: IngestSummary) -> "IngestReply":
        def count(status: FileStatus) -> int:
            return summary.by_status.get(status, 0)

        return cls(
            indexed=count(FileStatus.INDEXED),
            unchanged=count(FileStatus.UNCHANGED),
            merged=count(FileStatus.MERGED),
            empty=count(FileStatus.EMPTY),
            failed=count(FileStatus.FAILED),
            removed=len(summary.removed),
            chunks_written=summary.chunks_written,
            sources=list(summary.uris),
            failures=dict(list(summary.failures.items())[:_MAX_FAILURES]),
        )


class PassageReply(BaseModel):
    rank: int
    source: str = Field(description="Path or URL to cite")
    url: str | None = Field(description="Published page, when there is one")
    headings: list[str] = Field(description="Page title, section, subsection")
    text: str
    similarity: float = Field(description="Closeness in meaning to the query, at most 1")
    chunk_id: UUID = Field(description="Give it to get_source as around_chunk to read around it")
    offset: int = Field(description="Where the passage starts in the document")

    @classmethod
    def of(cls, passage: Passage) -> "PassageReply":
        return cls(
            rank=passage.rank,
            source=passage.source_uri,
            url=passage.public_url,
            headings=list(passage.heading_path),
            text=passage.content,
            similarity=round(passage.similarity, 3),
            chunk_id=passage.chunk_id,
            offset=passage.char_start,
        )


class SearchReply(BaseModel):
    search_id: UUID
    weak_match: bool = Field(description="True when nothing in the index is close to the query")
    note: str | None
    passages: list[PassageReply]

    @classmethod
    def of(cls, result: SearchResult, note: str | None) -> "SearchReply":
        return cls(
            search_id=result.search_id,
            weak_match=result.weak_match,
            note=note,
            passages=[PassageReply.of(passage) for passage in result.passages],
        )


class SourceItem(BaseModel):
    uri: str
    title: str
    collection: str
    chunks: int


class SourcesReply(BaseModel):
    totals: dict[str, int] = Field(description="Documents per collection, in the whole index")
    sources: list[SourceItem]
    next_cursor: str | None = Field(description="Give it as cursor to get the next page")

    @classmethod
    def of(cls, page: SourcePage) -> "SourcesReply":
        return cls(
            totals=page.totals,
            sources=[
                SourceItem(
                    uri=item.uri,
                    title=item.title,
                    collection=item.collection,
                    chunks=item.chunk_count,
                )
                for item in page.items
            ],
            next_cursor=page.next_cursor,
        )


class SourceReply(BaseModel):
    uri: str
    title: str
    public_url: str | None
    text: str
    offset: int
    total_chars: int
    next_offset: int | None = Field(description="Give it as offset to read on; null at the end")
