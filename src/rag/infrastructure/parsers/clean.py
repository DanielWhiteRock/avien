"""The text of a chunk as the embedding model should read it, per format."""

from rag.domain.types import MediaType
from rag.infrastructure.parsers.markdown import strip_markdown
from rag.infrastructure.parsers.rst_markup import strip_markup


def clean(text: str, media_type: MediaType) -> str:
    match media_type:
        case MediaType.RST:
            return strip_markup(text)
        case MediaType.MARKDOWN | MediaType.HTML:
            return strip_markdown(text)
        case _:
            return text
