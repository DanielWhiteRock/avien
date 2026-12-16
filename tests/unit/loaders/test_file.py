import unicodedata
from pathlib import Path

import pytest

from rag.domain.errors import (
    DocumentTooLarge,
    NoTextFound,
    TargetNotAllowed,
    TargetNotVisible,
    UnsupportedMedia,
)
from rag.domain.ingest_types import IngestTarget
from rag.domain.types import MediaType, RawDocument
from rag.infrastructure.loaders.file import FileLoader, Root

HOST = "/Users/x/aiven-rag-mcp/inbox"


@pytest.fixture
def folders(tmp_path: Path) -> Path:
    files = {
        "inbox/notes.md": "# Notes",
        "inbox/team/b.txt": "b",
        "inbox/team/a.pdf": "%PDF",
        "inbox/team/.hidden/c.md": "c",
        "inbox/team/.DS_Store": "x",
        "inbox/team/photo.png": "x",
        "repo/docs/products/kafka.rst": "Kafka\n=====\n",
        "repo/README.md": "# Repo",
        "repo/.github/a.md": "a",
        "repo/.git/b.md": "b",
        "repo/page.html": "<p>",
        "secret.md": "secret",
    }
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return tmp_path


@pytest.fixture
def loader(folders: Path) -> FileLoader:
    docs = Root("", folders / "repo", "aiven-docs", frozenset({".md", ".rst"}))
    return FileLoader(docs, Root("inbox/", folders / "inbox"), HOST, max_bytes=100)


def load(loader: FileLoader, path: str) -> list[RawDocument]:
    batch = loader.open(IngestTarget(path=path))
    return [batch.load(uri) for uri in batch.uris]


@pytest.mark.parametrize(
    "path",
    ["notes.md", "./notes.md", "inbox/notes.md", f"{HOST}/notes.md", f" {HOST}//notes.md "],
)
def test_inbox_file_is_found_by_any_of_its_names(loader: FileLoader, path: str) -> None:
    (document,) = load(loader, path)
    assert (document.uri, document.data) == ("inbox/notes.md", b"# Notes")
    assert (document.collection, document.media_type) == ("user", MediaType.MARKDOWN)


def test_inbox_file_is_found_by_its_container_path(loader: FileLoader, folders: Path) -> None:
    assert load(loader, f"{folders}/inbox/notes.md")[0].uri == "inbox/notes.md"


@pytest.mark.parametrize(
    "path", ["/Users/x/Desktop/my notes.md", "~/my notes.md", "C:\\docs\\my notes.md"]
)
def test_path_outside_the_inbox_says_what_to_do(loader: FileLoader, path: str) -> None:
    with pytest.raises(TargetNotVisible) as error:
        load(loader, path)
    assert HOST in str(error.value)
    assert "copy" in str(error.value).lower()
    assert 'path "inbox/my notes.md"' in str(error.value)


def test_missing_file_in_the_inbox_says_so(loader: FileLoader) -> None:
    with pytest.raises(TargetNotVisible, match=r"nothing\.md"):
        load(loader, "inbox/nothing.md")


@pytest.mark.parametrize("path", ["inbox/../secret.md", "../secret.md", f"{HOST}/../../secret.md"])
def test_dotdot_escapes_are_refused(loader: FileLoader, path: str) -> None:
    with pytest.raises(TargetNotAllowed):
        load(loader, path)


def test_symlink_escapes_are_refused(loader: FileLoader, folders: Path) -> None:
    (folders / "inbox/link.md").symlink_to(folders / "secret.md")
    (folders / "inbox/linked").symlink_to(folders)
    for path in ("inbox/link.md", "inbox/linked/secret.md", "inbox/linked"):
        with pytest.raises(TargetNotAllowed):
            load(loader, path)
    assert loader.read_text("inbox/link.md") is None


def test_symlink_inside_a_folder_is_refused_when_it_is_read(
    loader: FileLoader, folders: Path
) -> None:
    (folders / "inbox/team/link.md").symlink_to(folders / "secret.md")
    batch = loader.open(IngestTarget(path="inbox/team"))
    assert "inbox/team/link.md" in batch.uris
    with pytest.raises(TargetNotAllowed):
        batch.load("inbox/team/link.md")


def test_folder_yields_every_supported_file_sorted(loader: FileLoader) -> None:
    batch = loader.open(IngestTarget(path="inbox"))
    assert batch.uris == ("inbox/notes.md", "inbox/team/a.pdf", "inbox/team/b.txt")


def test_docs_are_markdown_and_rst_only_without_git_internals(
    loader: FileLoader, folders: Path
) -> None:
    documents = load(loader, str(folders / "repo"))
    uris = [document.uri for document in documents]
    assert uris == [".github/a.md", "README.md", "docs/products/kafka.rst"]
    assert {document.collection for document in documents} == {"aiven-docs"}


COMMIT = "9848c927b389232adede0edcf0a4b6d8acab0a63"


def test_docs_link_to_the_exact_version_that_was_indexed(loader: FileLoader, folders: Path) -> None:
    """Aiven's site shows today's docs, and some of the old pages are gone."""
    (folders / "repo/.git/HEAD").write_text(COMMIT + "\n")
    (document,) = load(loader, "docs/products/kafka.rst")
    base = "https://github.com/aiven/devportal/blob"
    assert document.public_url == f"{base}/{COMMIT}/docs/products/kafka.rst"
    assert load(loader, "inbox/notes.md")[0].public_url is None


@pytest.mark.parametrize("head", [None, "ref: refs/heads/main\n"])
def test_docs_of_an_unknown_version_have_no_link(
    loader: FileLoader, folders: Path, head: str | None
) -> None:
    if head:
        (folders / "repo/.git/HEAD").write_text(head)
    assert load(loader, "docs/products/kafka.rst")[0].public_url is None


def test_docs_page_is_found_by_its_repository_path(loader: FileLoader) -> None:
    assert load(loader, "docs/products/kafka.rst")[0].collection == "aiven-docs"


def test_folder_without_documents_says_so(loader: FileLoader, folders: Path) -> None:
    (folders / "inbox/empty").mkdir()
    with pytest.raises(NoTextFound, match="inbox/empty"):
        load(loader, "inbox/empty")


def test_unsupported_file_lists_what_is_supported(loader: FileLoader) -> None:
    with pytest.raises(UnsupportedMedia, match=r"\.md.*\.pdf"):
        load(loader, "inbox/team/photo.png")


def test_too_large_file_is_refused_without_reading_it(loader: FileLoader, folders: Path) -> None:
    (folders / "inbox/big.md").write_text("x" * 101)
    with pytest.raises(DocumentTooLarge, match=r"big\.md"):
        load(loader, "inbox/big.md")


def test_collection_can_be_chosen_for_own_files(loader: FileLoader) -> None:
    batch = loader.open(IngestTarget(path="notes.md", collection="team-x"))
    assert batch.load("inbox/notes.md").collection == "team-x"


def test_read_text_for_includes(loader: FileLoader) -> None:
    assert loader.read_text("README.md") == "# Repo"
    assert loader.read_text("missing.rst") is None
    assert loader.read_text("docs") is None


@pytest.mark.parametrize("path", ["README.md", "docs"])
def test_short_name_never_means_a_file_of_the_docs(loader: FileLoader, path: str) -> None:
    """Somebody who says "ingest README.md" means their own."""
    with pytest.raises(TargetNotVisible, match="Copy"):
        load(loader, path)


@pytest.mark.parametrize("path", ["NOTES.md", "inbox/Notes.MD"])
def test_other_letter_case_is_the_same_source(loader: FileLoader, path: str) -> None:
    assert load(loader, path)[0].uri == "inbox/notes.md"


def test_both_spellings_of_an_accent_are_the_same_source(loader: FileLoader, folders: Path) -> None:
    (folders / "inbox" / unicodedata.normalize("NFD", "café.md")).write_text("x")
    names = [unicodedata.normalize(form, "café.md") for form in ("NFC", "NFD")]
    (first,), (second,) = (load(loader, name) for name in names)
    assert first.uri == second.uri
