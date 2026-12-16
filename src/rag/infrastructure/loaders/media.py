"""Which format a file name or a content type stands for."""

from pathlib import PurePosixPath

from rag.domain.types import MediaType

_PLAIN = (
    ".txt .text .log .csv .tsv .json .yaml .yml .toml .ini .cfg .xml .sql .py .sh .js .ts .java .go"
)
SUFFIXES = {
    ".md": MediaType.MARKDOWN,
    ".markdown": MediaType.MARKDOWN,
    ".mdx": MediaType.MARKDOWN,
    ".rst": MediaType.RST,
    ".html": MediaType.HTML,
    ".htm": MediaType.HTML,
    ".pdf": MediaType.PDF,
} | dict.fromkeys(_PLAIN.split(), MediaType.TEXT)
SUPPORTED = "Supported: .md, .rst, .html, .txt, .pdf with text, and plain-text data or code files."
_CONTENT_TYPES = {
    "text/html": MediaType.HTML,
    "application/xhtml+xml": MediaType.HTML,
    "text/markdown": MediaType.MARKDOWN,
    "text/x-markdown": MediaType.MARKDOWN,
    "text/x-rst": MediaType.RST,
    "text/prs.fallenstein.rst": MediaType.RST,
    "application/pdf": MediaType.PDF,
    "application/json": MediaType.TEXT,
    "application/xml": MediaType.TEXT,
    "application/yaml": MediaType.TEXT,
}


def from_name(name: str) -> MediaType | None:
    return SUFFIXES.get(PurePosixPath(name).suffix.lower())


def from_content_type(content_type: str, name: str) -> MediaType | None:
    """The declared type decides, unless it is too general to say anything."""
    declared = content_type.split(";")[0].strip().lower()
    if declared in _CONTENT_TYPES:
        return _CONTENT_TYPES[declared]
    if declared in {"", "application/octet-stream", "binary/octet-stream"}:
        return from_name(name)
    if declared.startswith("text/"):
        return from_name(name) or MediaType.TEXT
    return None
