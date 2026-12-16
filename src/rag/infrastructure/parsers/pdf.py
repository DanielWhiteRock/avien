"""PDFs that contain text. Scans are refused, not indexed as empty."""

import io

from pypdf import PdfReader

from rag.domain.errors import DocumentTooLarge, NoTextFound, UnsupportedMedia
from rag.domain.types import MediaType, ParsedDocument, RawDocument, Section
from rag.infrastructure.parsers.sections import name_from


def _read(document: RawDocument, max_pages: int) -> tuple[str, list[str]]:
    try:
        reader = PdfReader(io.BytesIO(document.data))
        if (count := len(reader.pages)) > max_pages:
            raise DocumentTooLarge(
                f"{document.uri} has {count:,} pages; the limit is {max_pages:,}. Split it first."
            )
        title = (reader.metadata.title if reader.metadata else None) or ""
        return title.strip(), [page.extract_text() for page in reader.pages]
    except DocumentTooLarge:
        raise
    except Exception as error:  # pypdf raises many unrelated types on damaged files
        raise UnsupportedMedia(f"The PDF {document.uri} could not be read: {error}") from error


class PdfParser:
    media_types = frozenset({MediaType.PDF})

    def __init__(self, max_pages: int = 1000) -> None:
        self._max_pages = max_pages

    def parse(self, document: RawDocument) -> ParsedDocument:
        title, pages = _read(document, self._max_pages)
        if title.lower() in {"", "untitled"}:
            title = name_from(document.uri)
        text = ""
        sections: list[Section] = []
        for number, page in enumerate(pages, start=1):
            page_text = page.replace("\x00", "").strip()
            if not page_text:
                continue
            start = len(text)
            text += page_text + "\n\n"
            sections.append(
                Section(
                    heading_path=(title, f"Page {number}"), origin_path=document.uri,
                    char_start=start, char_end=len(text),
                )
            )  # fmt: skip
        if not sections:
            raise NoTextFound(
                f"No text found in {document.uri}. It looks scanned, and scanned PDFs are "
                "not supported; convert it to text first."
            )
        return ParsedDocument(title=title, text=text, sections=tuple(sections))
