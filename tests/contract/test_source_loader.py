"""What every loader promises: listing first, reading later, only its own targets."""

from pathlib import Path

import httpx
import pytest

from rag.domain.ingest_types import IngestTarget
from rag.domain.ports.ingestion import SourceLoader
from rag.infrastructure.loaders.file import FileLoader, Root
from rag.infrastructure.loaders.text import TextLoader
from rag.infrastructure.loaders.url import UrlLoader

TARGETS = {
    "text": IngestTarget(text="# Hello", name="greeting"),
    "file": IngestTarget(path="inbox/a.md"),
    "url": IngestTarget(url="https://example.com/a.md"),
}
URIS = {"text": "text:greeting", "file": "inbox/a.md", "url": "https://example.com/a.md"}


@pytest.fixture
def loaders(tmp_path: Path) -> dict[str, SourceLoader]:
    for name in ("docs", "inbox"):
        (tmp_path / name).mkdir()
    (tmp_path / "inbox/a.md").write_text("# Hello")
    answer = httpx.Response(200, text="# Hello")
    client = httpx.Client(transport=httpx.MockTransport(lambda _: answer))
    roots = Root("", tmp_path / "docs", "aiven-docs"), Root("inbox/", tmp_path / "inbox")
    return {
        "text": TextLoader(),
        "file": FileLoader(*roots, "/host/inbox", max_bytes=100),
        "url": UrlLoader(client, lambda _: ["93.184.215.14"], max_bytes=100),
    }


@pytest.mark.parametrize("kind", TARGETS)
def test_supports_only_its_own_kind(kind: str, loaders: dict[str, SourceLoader]) -> None:
    supported = [name for name, loader in loaders.items() if loader.supports(TARGETS[kind])]
    assert supported == [kind]


@pytest.mark.parametrize("kind", TARGETS)
def test_lists_then_loads(kind: str, loaders: dict[str, SourceLoader]) -> None:
    batch = loaders[kind].open(TARGETS[kind])
    assert batch.uris == (URIS[kind],)
    document = batch.load(URIS[kind])
    assert (document.uri, document.kind, document.data) == (URIS[kind], kind, b"# Hello")
    assert (document.media_type, document.collection) == ("markdown", "user")
