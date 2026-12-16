"""The parser for every format. A new format is one more entry here."""

from rag.domain.ports.ingestion import DocumentParser
from rag.domain.types import MediaType
from rag.infrastructure.parsers.html import HtmlParser
from rag.infrastructure.parsers.markdown import MarkdownParser
from rag.infrastructure.parsers.pdf import PdfParser
from rag.infrastructure.parsers.plain import PlainTextParser
from rag.infrastructure.parsers.rst import RstParser
from rag.infrastructure.parsers.rst_resolver import Reader


def build_parsers(read: Reader) -> dict[MediaType, DocumentParser]:
    parsers: list[DocumentParser] = [
        RstParser(read),
        MarkdownParser(),
        HtmlParser(),
        PdfParser(),
        PlainTextParser(),
    ]
    return {media_type: parser for parser in parsers for media_type in parser.media_types}
