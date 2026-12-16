"""A first start must not wait for the model: every chunk's vector is in the seed file."""

import json
from pathlib import Path

from rag.domain.chunk_rules import embed_sha256
from rag.infrastructure.embedding.onnx import BGE_SMALL
from rag.infrastructure.embedding.seed_file import SeedFileLookup
from tests.quality.test_corpus_chunks import Page, pages  # noqa: F401  (a fixture)

SEED = Path(__file__).parents[2] / "seeds/embeddings"


def test_no_embedding_has_to_be_computed(pages: dict[str, Page]) -> None:  # noqa: F811
    included = {uri for page in pages.values() for uri in page.document.included}
    needed = {
        embed_sha256(chunk.embed_text)
        for uri, page in pages.items()
        if uri not in included
        for chunk in page.chunks
    }
    missing = needed - set(SeedFileLookup(SEED, BGE_SMALL).find(sorted(needed)))
    assert not missing, f"{len(missing)} of {len(needed)}; run: make seed-embeddings"


def test_seed_holds_nothing_outdated(pages: dict[str, Page]) -> None:  # noqa: F811
    hashes = {embed_sha256(c.embed_text) for page in pages.values() for c in page.chunks}
    manifest = json.loads((SEED / "manifest.json").read_text())
    assert manifest["count"] <= len(hashes)
    assert manifest["docs_commit"] == "9848c927b389232adede0edcf0a4b6d8acab0a63"
