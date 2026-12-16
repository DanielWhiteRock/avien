from rag.domain.types import MediaType, ParsedDocument, RawDocument, SourceKind


def raw(data: str | bytes, media_type: MediaType, uri: str = "inbox/my-file.x") -> RawDocument:
    return RawDocument(
        uri=uri, kind=SourceKind.FILE, media_type=media_type, collection="user",
        data=data.encode() if isinstance(data, str) else data,
    )  # fmt: skip


def outline(doc: ParsedDocument) -> list[tuple[tuple[str, ...], str]]:
    """Heading path and trimmed body of every section."""
    return [(s.heading_path, doc.text[s.char_start : s.char_end].strip()) for s in doc.sections]
