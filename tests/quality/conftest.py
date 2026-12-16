import os
from pathlib import Path

import pytest


@pytest.fixture(scope="session")
def corpus_dir() -> Path:
    """The real Aiven docs: `make test` copies them out of the running stack."""
    folder = Path(os.environ.get("DOCS_DIR", ".corpus"))
    if not (folder / "docs").is_dir():
        pytest.skip("no copy of the docs; run `make up` and `make .corpus`")
    return folder


@pytest.fixture(scope="session")
def corpus_uris(corpus_dir: Path) -> list[str]:
    found = [path.relative_to(corpus_dir) for path in corpus_dir.rglob("*")]
    return sorted(
        str(path) for path in found if path.suffix in {".md", ".rst"} and path.parts[0] != ".git"
    )
