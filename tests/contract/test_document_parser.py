"""What every parser promises, whatever the format."""

import pytest

from rag.domain.ports.ingestion import DocumentParser
from rag.domain.types import MediaType
from rag.infrastructure.parsers.html import HtmlParser
from rag.infrastructure.parsers.markdown import MarkdownParser
from rag.infrastructure.parsers.pdf import PdfParser
from rag.infrastructure.parsers.plain import PlainTextParser
from rag.infrastructure.parsers.rst import RstParser
from tests.unit.parsers.helpers import raw
from tests.unit.parsers.test_pdf import pdf

PARSERS: list[tuple[DocumentParser, MediaType, str | bytes]] = [
    (RstParser(lambda _: None), MediaType.RST, "T\n=\n\nOne\n\nA\n-\n\nTwo"),
    (MarkdownParser(), MediaType.MARKDOWN, "# T\nOne\n\n## A\n\nTwo"),
    (HtmlParser(), MediaType.HTML, "<h1>T</h1><p>One</p><h2>A</h2><p>Two</p>"),
    (PdfParser(), MediaType.PDF, pdf("One", "Two")),
    (PlainTextParser(), MediaType.TEXT, "One\n\nTwo"),
]
each_parser = pytest.mark.parametrize(
    ("parser", "media_type", "data"), PARSERS, ids=[str(case[1]) for case in PARSERS]
)


@each_parser
def test_declares_its_type(
    parser: DocumentParser, media_type: MediaType, data: str | bytes
) -> None:
    assert parser.media_types == {media_type}


@each_parser
def test_keeps_the_text_in_ordered_sections_under_the_title(
    parser: DocumentParser, media_type: MediaType, data: str | bytes
) -> None:
    doc = parser.parse(raw(data, media_type))
    assert doc.title
    position = 0
    for section in doc.sections:
        assert position <= section.char_start <= section.char_end <= len(doc.text)
        assert section.heading_path[0] == doc.title
        assert section.origin_path == "inbox/my-file.x"
        position = section.char_end
    covered = "".join(doc.text[s.char_start : s.char_end] for s in doc.sections)
    assert "One" in covered
    assert "Two" in covered


@each_parser
def test_is_repeatable(parser: DocumentParser, media_type: MediaType, data: str | bytes) -> None:
    assert parser.parse(raw(data, media_type)) == parser.parse(raw(data, media_type))


@pytest.mark.parametrize(
    "parser", [case[0] for case in PARSERS if case[1] not in {MediaType.PDF, MediaType.HTML}]
)
def test_windows_file_parses_like_a_unix_one(parser: DocumentParser) -> None:
    media_type = next(iter(parser.media_types))
    unix = parser.parse(raw("Café\n\nOne\n", media_type))
    windows = parser.parse(raw("Café\r\n\r\nOne\r\n".encode("cp1252"), media_type))
    assert windows == unix
