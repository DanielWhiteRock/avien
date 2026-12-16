"""The parser against every real page, not only against examples we thought of."""

import re
from pathlib import Path

import pytest

from rag.domain.types import MediaType, ParsedDocument, RawDocument, SourceKind
from rag.infrastructure.parsers.rst import RstParser


@pytest.fixture(scope="module")
def pages(corpus_dir: Path, corpus_uris: list[str]) -> dict[str, ParsedDocument]:
    def read(uri: str) -> str | None:
        path = corpus_dir / uri
        return path.read_text() if path.is_file() else None

    parser = RstParser(read)
    return {
        uri: parser.parse(
            RawDocument(
                uri=uri, kind=SourceKind.FILE, media_type=MediaType.RST,
                data=(corpus_dir / uri).read_bytes(), collection="aiven-docs",
            )
        )
        for uri in corpus_uris
        if uri.endswith(".rst")
    }  # fmt: skip


def test_the_corpus_is_the_one_we_expect(corpus_uris: list[str]) -> None:
    assert len(corpus_uris) == 845


def test_no_page_has_a_missing_include(pages: dict[str, ParsedDocument]) -> None:
    assert [warning for page in pages.values() for warning in page.warnings] == []


def test_no_page_shows_an_unresolved_variable(pages: dict[str, ParsedDocument]) -> None:
    # An include file on its own lacks the definitions its page brings in.
    included = {uri for page in pages.values() for uri in page.included}
    left = {
        uri: found
        for uri, page in pages.items()
        if uri not in included
        and (found := re.findall(r"^[^|\n]*\|(\w+)\|[^|\n]*$", page.text, re.MULTILINE))
    }
    assert left == {}
