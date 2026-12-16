from uuid import uuid4

import pytest
from pydantic import ValidationError

from rag.domain.ingest_types import CompletenessReport, FileStatus, IngestTarget
from rag.domain.search_types import SearchOrigin, SearchQuery
from rag.domain.types import Chunk


@pytest.mark.parametrize(
    "fields",
    [
        {},
        {"path": "a.md", "url": "https://example.com"},
        {"text": "hello", "name": "n", "path": "a.md"},
        {"path": ""},
    ],
)
def test_target_is_exactly_one_thing(fields: dict[str, str]) -> None:
    with pytest.raises(ValidationError, match="exactly one of text, path or url"):
        IngestTarget(**fields)


@pytest.mark.parametrize("name", [None, "", "   "])
def test_text_needs_a_name_to_be_cited_by(name: str | None) -> None:
    with pytest.raises(ValidationError, match="name"):
        IngestTarget(text="hello", name=name)


def test_blank_text_is_refused() -> None:
    with pytest.raises(ValidationError, match="empty"):
        IngestTarget(text=" \n", name="n")


@pytest.mark.parametrize("text", ["", "   ", "x" * 2001])
def test_query_length_is_limited(text: str) -> None:
    with pytest.raises(ValidationError):
        SearchQuery(text=text, origin=SearchOrigin.MCP)


def test_query_loses_characters_that_postgres_refuses() -> None:
    assert SearchQuery(text="a\x00b", origin=SearchOrigin.MCP).text == "ab"


@pytest.mark.parametrize("top_k", [0, 21])
def test_top_k_is_limited(top_k: int) -> None:
    with pytest.raises(ValidationError):
        SearchQuery(text="q", top_k=top_k, origin=SearchOrigin.MCP)


def report(indexed: int, merged: int, *problems: str, pending: int = 0) -> CompletenessReport:
    return CompletenessReport(
        files_scanned=845,
        by_status={
            FileStatus.INDEXED: indexed,
            FileStatus.MERGED: merged,
            FileStatus.PENDING: pending,
        },
        problems=problems,
    )


def test_complete_when_every_file_is_accounted_for() -> None:
    assert report(828, 17).complete


def test_incomplete_when_one_file_has_no_outcome() -> None:
    assert not report(827, 17).complete


def test_incomplete_while_a_file_is_pending() -> None:
    assert not report(827, 17, pending=1).complete


def test_incomplete_when_there_is_a_problem() -> None:
    assert not report(828, 17, "docs/x.rst: 120 characters in no chunk").complete


def test_models_cannot_be_changed_after_creation() -> None:
    query = SearchQuery(text="q", origin=SearchOrigin.MCP)
    with pytest.raises(ValidationError, match="frozen"):
        query.text = "other"  # type: ignore[misc]


def test_chunk_offsets_must_match_its_content() -> None:
    with pytest.raises(ValidationError, match="offsets"):
        Chunk(
            ordinal=0, heading_path=("A",), origin_path=str(uuid4()), char_start=0, char_end=4,
            content="hello", embed_text="A\n\nhello", token_count=2,
        )  # fmt: skip
