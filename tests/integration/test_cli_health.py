"""`rag health` is what Compose and a person ask when something looks wrong."""

from pathlib import Path

import pytest

from rag.entrypoints.cli import main


@pytest.fixture(autouse=True)
def log_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("LOG_DIR", str(tmp_path))


def test_health_is_ok_on_a_migrated_database(
    database_url: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    assert main(["health"]) == 0
    assert "database ok" in capsys.readouterr().out


def test_health_explains_an_unreachable_database(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://rag:secret@127.0.0.1:1/rag")
    assert main(["health"]) == 1
    captured = capsys.readouterr()
    assert "docker compose up" in captured.err
    assert "secret" not in captured.err + captured.out


def test_migrate_can_be_repeated(database_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", database_url)
    assert main(["migrate"]) == 0
