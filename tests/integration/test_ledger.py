from uuid import UUID

import psycopg

from rag.domain.ingest_types import FileOutcome, FileStatus, IngestOrigin, LedgerEntry
from rag.infrastructure.postgres.ledger import PostgresLedger
from rag.infrastructure.postgres.pool import Database
from rag.infrastructure.postgres.sources import PostgresSources
from tests.integration.store import chunks, source, start_run

INDEXED = FileOutcome(status=FileStatus.UNCHANGED)


def index(database: Database, run_id: UUID, uri: str, uncovered_chars: int = 0) -> None:
    PostgresSources(database).replace(
        source(uri, uncovered_chars=uncovered_chars),
        chunks("text", "more"),
        LedgerEntry(run_id=run_id, uri=uri),
    )


def test_next_pending_returns_each_file_once_then_none(database: Database) -> None:
    ledger = PostgresLedger(database)
    run_id = start_run(database, "b", "a", "c")
    seen = []
    while uri := ledger.next_pending(run_id):
        seen.append(uri)
        ledger.mark(run_id, uri, INDEXED)
    assert seen == ["a", "b", "c"]


def test_open_run_resumes_an_unfinished_run_and_checks_every_file_again(
    database: Database,
) -> None:
    ledger = PostgresLedger(database)
    first = ledger.open_run(IngestOrigin.SETUP, "docs", ["a", "b"])
    ledger.mark(first, "a", INDEXED)
    # "a" may have changed since the crash, so it is looked at again; its hash makes that cheap.
    assert ledger.open_run(IngestOrigin.SETUP, "docs", ["a", "c"]) == first
    report = ledger.completeness("docs", ["a", "c"])
    assert report.files_scanned == 2
    assert report.by_status == {FileStatus.PENDING: 2}


def test_finished_run_and_other_targets_are_not_resumed(database: Database) -> None:
    ledger = PostgresLedger(database)
    first = ledger.open_run(IngestOrigin.SETUP, "docs", ["a"])
    other = ledger.open_run(IngestOrigin.SETUP, "inbox", ["a"])
    ledger.mark(first, "a", INDEXED)
    ledger.close(first, chunks=0, reused=0, computed=0)
    assert len({first, other, ledger.open_run(IngestOrigin.SETUP, "docs", ["a"])}) == 3


def test_close_counts_and_names_the_result(database: Database, db: psycopg.Connection) -> None:
    ledger = PostgresLedger(database)
    run_id = start_run(database, "a", "b")
    ledger.mark(run_id, "a", INDEXED)
    ledger.mark(run_id, "b", FileOutcome(status=FileStatus.FAILED, reason="broken"))
    counts = ledger.close(run_id, chunks=5, reused=2, computed=3)
    assert counts == {FileStatus.UNCHANGED: 1, FileStatus.FAILED: 1}
    assert ledger.failures(run_id) == {"b": "broken"}
    row = db.execute("select status, chunks_written, ended_at is not null from ingest_runs")
    assert row.fetchone() == ("partial", 5, True)


def test_complete_run(database: Database) -> None:
    run_id = start_run(database, "a", "b", "inc")
    index(database, run_id, "a")
    index(database, run_id, "b")
    merged = FileOutcome(status=FileStatus.MERGED, merged_into=("a",))
    PostgresLedger(database).mark(run_id, "inc", merged)
    report = PostgresLedger(database).completeness("t", ["a", "b", "inc"])
    assert report.problems == ()
    assert report.complete


def test_never_ingested_target_is_a_problem(database: Database) -> None:
    report = PostgresLedger(database).completeness("t", ["a"])
    assert report.problems == ("t was never ingested",)


def test_every_kind_of_gap_is_named(database: Database, db: psycopg.Connection) -> None:
    run_id = start_run(database, "short", "gone", "lossy", "failed", "pending", "removed")
    for uri in ("short", "gone", "removed"):
        index(database, run_id, uri)
    index(database, run_id, "lossy", uncovered_chars=12)
    outcome = FileOutcome(status=FileStatus.FAILED, reason="too large")
    PostgresLedger(database).mark(run_id, "failed", outcome)
    db.execute(
        "delete from chunks using sources s where s.id = source_id "
        "and uri = 'short' and ordinal = 1"
    )
    db.execute("delete from sources where uri = 'gone'")
    on_disk = ["short", "gone", "lossy", "failed", "pending", "new"]
    assert PostgresLedger(database).completeness("t", on_disk).problems == (
        "failed: too large",
        "gone: listed as indexed but not in the index",
        "lossy: 12 characters are in no chunk",
        "new: on disk but never ingested",
        "pending: not processed yet",
        "removed: ingested but no longer on disk",
        "short: 1 of 2 chunks are stored",
    )
