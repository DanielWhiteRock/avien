"""Text given directly in the request."""

from rag.domain.ingest_types import IngestTarget
from rag.domain.types import MediaType, RawDocument, SourceKind
from rag.infrastructure.loaders.batch import Batch
from rag.infrastructure.loaders.media import from_name


class TextLoader:
    def supports(self, target: IngestTarget) -> bool:
        return target.text is not None

    def open(self, target: IngestTarget) -> Batch:
        name = (target.name or "").strip()
        document = RawDocument(
            uri=f"text:{name}",
            kind=SourceKind.TEXT,
            # Text from a conversation is usually Markdown; plain text reads the same in it.
            media_type=MediaType.RST if from_name(name) is MediaType.RST else MediaType.MARKDOWN,
            data=(target.text or "").encode("utf-8", errors="replace"),
            collection=target.collection,
        )
        return Batch((document.uri,), lambda _: document)
