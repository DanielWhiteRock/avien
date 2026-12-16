"""Look at what is in the index, and read a document around a passage."""

from uuid import UUID

from rag.domain.errors import SourceNotFound
from rag.domain.ports.storage import SourceReader
from rag.domain.search_types import SourceExcerpt, SourcePage


class BrowseSources:
    def __init__(self, sources: SourceReader) -> None:
        self._sources = sources

    def list(
        self, collection: str | None = None, prefix: str = "", limit: int = 50,
        cursor: str | None = None,
    ) -> SourcePage:  # fmt: skip
        return self._sources.list(collection, prefix, limit, cursor)

    def read(
        self, uri: str, *, around_chunk: UUID | None = None, offset: int = 0,
        max_chars: int = 8000,
    ) -> SourceExcerpt:  # fmt: skip
        document = self._sources.get(uri)
        if document is None:
            raise SourceNotFound(f"No source is named {uri}. Use list_sources to see the names.")
        text = document.content
        if around_chunk is not None:
            span = self._sources.chunk_span(uri, around_chunk)
            if span is None:
                raise SourceNotFound(
                    f"{uri} no longer has that passage; it was ingested again since. "
                    "Please search again."
                )
            offset = _centred(text, span, max_chars)
        part = text[offset : offset + max_chars]
        end = offset + len(part)
        return SourceExcerpt(
            uri=document.uri,
            title=document.title,
            public_url=document.public_url,
            text=part,
            offset=offset,
            total_chars=len(text),
            next_offset=end if end < len(text) else None,
        )


def _centred(text: str, span: tuple[int, int], max_chars: int) -> int:
    """Where to start so that the passage is in the middle, at the start of a line."""
    start, end = span
    spare = max_chars - (end - start)
    if spare <= 0:
        return start
    wanted = max(0, start - spare // 2)
    if wanted == 0:
        return 0
    line = text.find("\n", wanted - 1, start)
    return line + 1 if line != -1 else wanted
