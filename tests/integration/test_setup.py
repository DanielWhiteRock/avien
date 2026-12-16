"""The commands that a first start runs, with the real model and a small docs folder."""

from pathlib import Path

import psycopg
import pytest

from rag.entrypoints.cli import main


@pytest.fixture(autouse=True)
def environment(
    database_url: str, model_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, text in {
        "docs/docs/a.rst": "Kafka\n=====\n\nTopics hold events.\n",
        "docs/README.md": "# Readme\n\nBuild the docs.\n",
        "inbox/note.md": "# Note\n\nRemember the milk.\n",
    }.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    for name, value in {
        "DATABASE_URL": database_url,
        "MODEL_DIR": model_dir,
        "LOG_DIR": tmp_path / "logs",
        "DOCS_DIR": tmp_path / "docs",
        "INBOX_DIR": tmp_path / "inbox",
        "SEED_DIR": tmp_path / "seed",
    }.items():
        monkeypatch.setenv(name, str(value))


def test_setup_indexes_the_docs_and_can_be_repeated(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["setup"]) == 0
    first = capsys.readouterr().out
    assert "2 indexed; 2 chunks written, embeddings: 0 reused, 2 computed" in first
    assert "2 of 2 files accounted for\ncomplete" in first
    assert main(["setup"]) == 0
    assert "2 unchanged; 0 chunks written" in capsys.readouterr().out


def test_exported_seed_makes_the_model_unnecessary(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["setup", "--no-seed"])
    assert main(["export-seed", str(tmp_path / "seed"), "--docs-commit", "abc"]) == 0
    assert main(["reindex", "--yes"]) == 0
    assert "embeddings: 2 reused, 0 computed" in capsys.readouterr().out


def test_verify_fails_when_a_file_is_not_ingested(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["setup"])
    assert main(["verify"]) == 0
    (tmp_path / "docs/new.md").write_text("new")
    assert main(["verify"]) == 1
    assert "problem: new.md: on disk but never ingested" in capsys.readouterr().out


def test_own_document_is_ingested_and_deleted(capsys: pytest.CaptureFixture[str]) -> None:
    main(["setup"])
    assert main(["ingest", "note.md"]) == 0
    assert main(["delete", "inbox/note.md"]) == 0
    assert main(["delete", "inbox/note.md"]) == 1
    assert "no source is named inbox/note.md" in capsys.readouterr().out


def test_reindex_asks_first_because_own_documents_are_lost(
    db: psycopg.Connection, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["setup"])
    main(["ingest", "note.md"])
    assert main(["reindex"]) == 1
    assert "Your own 1 sources" in capsys.readouterr().out
    assert db.execute("select count(*) from sources").fetchone() == (3,)


def test_bad_target_is_explained_without_a_stack_trace(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["ingest", "/somewhere/else.md"]) == 1
    captured = capsys.readouterr()
    assert "Copy the file into that folder" in captured.err
    assert "Traceback" not in captured.err


def test_search_and_its_trace(capsys: pytest.CaptureFixture[str]) -> None:
    main(["setup"])
    capsys.readouterr()
    assert main(["search", "what do topics hold", "--top-k", "1"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("1. docs/a.rst  [Kafka]")
    search_id = out.split("search ")[-1].split(",")[0]
    assert main(["trace", search_id]) == 0
    assert '"source_uri": "docs/a.rst"' in capsys.readouterr().out
    assert main(["traces"]) == 0
    assert search_id in capsys.readouterr().out
    assert main(["metrics"]) == 0
    assert '"searches": 1' in capsys.readouterr().out


def test_empty_query_is_explained(capsys: pytest.CaptureFixture[str]) -> None:
    main(["setup"])
    assert main(["search", "  "]) == 1
    assert "the query is empty" in capsys.readouterr().err
