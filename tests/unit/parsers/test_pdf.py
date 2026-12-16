import io

import pytest
from reportlab.pdfgen.canvas import Canvas

from rag.domain.errors import DocumentTooLarge, NoTextFound, UnsupportedMedia
from rag.domain.types import MediaType, ParsedDocument
from rag.infrastructure.parsers.pdf import PdfParser
from tests.unit.parsers.helpers import outline, raw


def pdf(*pages: str, title: str | None = None) -> bytes:
    buffer = io.BytesIO()
    canvas = Canvas(buffer)
    if title:
        canvas.setTitle(title)
    for text in pages:
        if text:
            canvas.drawString(72, 720, text)
        else:
            canvas.rect(72, 600, 100, 100, fill=1)
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def parse(data: bytes) -> ParsedDocument:
    return PdfParser().parse(raw(data, MediaType.PDF, "inbox/user-guide.pdf"))


def test_each_page_is_a_section() -> None:
    doc = parse(pdf("Retention is 30 days", "Port is 5432", title="Manual"))
    assert outline(doc) == [
        (("Manual", "Page 1"), "Retention is 30 days"),
        (("Manual", "Page 2"), "Port is 5432"),
    ]


def test_untitled_pdf_is_named_after_its_file() -> None:
    assert parse(pdf("x")).title == "user guide"


def test_page_without_text_is_skipped_and_numbers_stay_right() -> None:
    assert [path[-1] for path, _ in outline(parse(pdf("a", "", "c")))] == ["Page 1", "Page 3"]


def test_scanned_pdf_is_refused() -> None:
    with pytest.raises(NoTextFound, match="scanned"):
        parse(pdf(""))


def test_broken_pdf_is_refused() -> None:
    with pytest.raises(UnsupportedMedia, match="could not be read"):
        parse(b"%PDF-1.7 broken")


def test_pdf_with_too_many_pages_is_refused() -> None:
    document = raw(pdf("a", "b", "c"), MediaType.PDF)
    with pytest.raises(DocumentTooLarge, match="3 pages"):
        PdfParser(max_pages=2).parse(document)
