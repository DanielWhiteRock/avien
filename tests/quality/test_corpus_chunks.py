"""Every real page, chunked with the real tokenizer: nothing too long, nothing lost."""

import re
from dataclasses import dataclass
from pathlib import Path

import pytest

from rag.domain.chunk_rules import SectionChunker
from rag.domain.coverage import uncovered_chars
from rag.domain.ports.ingestion import DocumentParser
from rag.domain.types import Chunk, MediaType, ParsedDocument, RawDocument, SourceKind
from rag.infrastructure.embedding.token_counter import BgeTokenCounter
from rag.infrastructure.parsers.clean import clean
from rag.infrastructure.parsers.markdown import MarkdownParser
from rag.infrastructure.parsers.rst import RstParser


@dataclass(frozen=True)
class Page:
    document: ParsedDocument
    chunks: tuple[Chunk, ...]


@pytest.fixture(scope="module")
def pages(corpus_dir: Path, corpus_uris: list[str], model_dir: Path) -> dict[str, Page]:
    def read(uri: str) -> str | None:
        path = corpus_dir / uri
        return path.read_text() if path.is_file() else None

    parsers: dict[MediaType, DocumentParser] = {
        MediaType.RST: RstParser(read),
        MediaType.MARKDOWN: MarkdownParser(),
    }
    chunker = SectionChunker(BgeTokenCounter(model_dir / "tokenizer.json"), clean)
    result: dict[str, Page] = {}
    for uri in corpus_uris:
        media_type = MediaType.RST if uri.endswith(".rst") else MediaType.MARKDOWN
        document = parsers[media_type].parse(
            RawDocument(
                uri=uri,
                kind=SourceKind.FILE,
                media_type=media_type,
                data=(corpus_dir / uri).read_bytes(),
                collection="aiven-docs",
            )
        )
        result[uri] = Page(document, chunker.chunk(document, media_type, uri))
    return result


def test_every_chunk_fits_the_model(pages: dict[str, Page]) -> None:
    longest = max(chunk.token_count for page in pages.values() for chunk in page.chunks)
    assert longest <= 450


def test_no_character_of_any_page_is_lost(pages: dict[str, Page]) -> None:
    lost = {uri: uncovered_chars(page.document, page.chunks) for uri, page in pages.items()}
    assert {uri: count for uri, count in lost.items() if count} == {}


def test_only_pages_without_text_have_no_chunk(pages: dict[str, Page], corpus_dir: Path) -> None:
    included = {uri for page in pages.values() for uri in page.document.included}
    without = [uri for uri, page in pages.items() if not page.chunks and uri not in included]
    words = {uri: (corpus_dir / uri).read_text() for uri in without}
    titles_only = re.compile(r"\s*(# )?[^\n]+\n*(=+\s+\.\. tableofcontents::\s*)?")
    assert {uri: text for uri, text in words.items() if not titles_only.fullmatch(text)} == {}
    assert len(without) == 21


@pytest.mark.parametrize("product", ["kafka", "mysql", "redis", "opensearch", "clickhouse"])
def test_parameters_name_their_product(product: str, pages: dict[str, Page]) -> None:
    chunks = pages[f"docs/products/{product}/reference/advanced-params.rst"].chunks
    parameter = next(chunk for chunk in chunks if chunk.heading_path[-1] == "ip_filter")
    assert product in parameter.embed_text.split("\n")[0].lower()


def test_resolved_limits_reach_the_chunks(pages: dict[str, Page]) -> None:
    chunks = pages["docs/products/mysql/concepts/max-number-of-connections.rst"].chunks
    assert any("is 75 per GiB" in chunk.embed_text for chunk in chunks)
