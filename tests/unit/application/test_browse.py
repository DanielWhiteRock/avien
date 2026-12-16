from uuid import UUID, uuid4

import pytest

from rag.application.browse import BrowseSources
from rag.domain.errors import SourceNotFound
from rag.domain.search_types import SourceDocument, SourcePage

TEXT = "".join(f"line {number:03d}\n" for number in range(100))  # 900 characters
CHUNK = uuid4()


class OneSource:
    def list(
        self, collection: str | None, prefix: str, limit: int, cursor: str | None
    ) -> SourcePage:
        raise NotImplementedError

    def get(self, uri: str) -> SourceDocument | None:
        if uri != "a.md":
            return None
        return SourceDocument(uri=uri, title="A", public_url=None, content=TEXT)

    def chunk_span(self, uri: str, chunk_id: UUID) -> tuple[int, int] | None:
        return (450, 486) if chunk_id == CHUNK else None


browse = BrowseSources(OneSource())


def test_reading_on_from_next_offset_gives_the_whole_text() -> None:
    text = ""
    offset: int | None = 0
    while offset is not None:
        part = browse.read("a.md", offset=offset, max_chars=200)
        assert len(part.text) <= 200
        text += part.text
        offset = part.next_offset
    assert text == TEXT


def test_around_a_chunk_it_is_in_the_middle_of_whole_lines() -> None:
    part = browse.read("a.md", around_chunk=CHUNK, max_chars=200)
    assert TEXT[450:486] in part.text
    assert part.text.startswith("line ")
    assert part.offset == TEXT.index(part.text)
    before = 450 - part.offset
    after = part.offset + len(part.text) - 486
    assert abs(before - after) <= 20


def test_chunk_longer_than_the_limit_starts_at_the_chunk() -> None:
    part = browse.read("a.md", around_chunk=CHUNK, max_chars=20)
    assert TEXT[450:].startswith(part.text)


def test_unknown_source_says_how_to_find_one() -> None:
    with pytest.raises(SourceNotFound, match="list_sources"):
        browse.read("b.md")


def test_chunk_that_was_replaced_says_so() -> None:
    with pytest.raises(SourceNotFound, match="search again"):
        browse.read("a.md", around_chunk=uuid4())


def test_offset_past_the_end_is_empty() -> None:
    part = browse.read("a.md", offset=5000)
    assert (part.text, part.next_offset) == ("", None)
