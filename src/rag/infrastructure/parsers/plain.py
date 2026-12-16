"""Text without structure: one section, named after the file."""

from rag.domain.types import MediaType, ParsedDocument, RawDocument
from rag.infrastructure.parsers.decode import decode
from rag.infrastructure.parsers.sections import build_sections, name_from


class PlainTextParser:
    media_types = frozenset({MediaType.TEXT})

    def parse(self, document: RawDocument) -> ParsedDocument:
        text = decode(document.data)
        title = name_from(document.uri)
        sections = build_sections(text, title, [], lambda _: document.uri)
        return ParsedDocument(title=title, text=text, sections=sections)
