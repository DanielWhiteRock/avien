"""The ingest checklist: every file is written down before work starts, so that a missing
one can be noticed."""

from collections.abc import Sequence
from uuid import UUID, uuid4

from rag.domain.ingest_types import CompletenessReport, FileOutcome, FileStatus, IngestOrigin
from rag.infrastructure.postgres.pool import Database

_FINAL_STATUS = """
case when not bool_or(status = 'failed') then 'succeeded'
     when bool_and(status = 'failed') then 'failed'
     else 'partial' end
"""
_PROBLEMS = """
with disk as (select unnest(%(on_disk)s::text[]) as uri),
listed as (
    select f.uri, f.status, f.reason, s.id as source_id, s.chunk_count, s.uncovered_chars,
           (select count(*) from chunks c where c.source_id = s.id) as stored
    from ingest_files f left join sources s on s.uri = f.uri
    where f.ingest_run_id = %(run_id)s
)
select coalesce(disk.uri, listed.uri) as uri,
    case
        when listed.uri is null then 'on disk but never ingested'
        when disk.uri is null then 'ingested but no longer on disk'
        when status = 'pending' then 'not processed yet'
        when status = 'failed' then coalesce(reason, 'failed')
        when status in ('merged', 'empty') then null
        when source_id is null then 'listed as indexed but not in the index'
        when stored <> chunk_count then
            format('%%s of %%s chunks are stored', stored, chunk_count)
        when uncovered_chars > 0 then
            format('%%s characters are in no chunk', uncovered_chars)
    end as problem
from disk full join listed on listed.uri = disk.uri
order by 1
"""


class PostgresLedger:
    def __init__(self, database: Database) -> None:
        self._database = database

    def open_run(self, origin: IngestOrigin, target: str, uris: Sequence[str]) -> UUID:
        with self._database.connection() as conn:
            row = conn.execute(
                "select id from ingest_runs where target = %s and status = 'running' "
                "order by started_at desc limit 1 for update",
                [target],
            ).fetchone()
            run_id: UUID = row["id"] if row else uuid4()
            # A resumed run checks every file again: one may have changed since the crash,
            # and for the others comparing a hash is enough.
            conn.execute("delete from ingest_files where ingest_run_id = %s", [run_id])
            conn.execute(
                "insert into ingest_runs (id, origin, target, status, files_scanned) "
                "values (%s, %s, %s, 'running', %s) "
                "on conflict (id) do update set files_scanned = excluded.files_scanned",
                [run_id, origin, target, len(uris)],
            )
            conn.execute(
                "insert into ingest_files (id, ingest_run_id, uri, status) "
                "select gen_random_uuid(), %s, uri, 'pending' from unnest(%s::text[]) as uri",
                [run_id, list(uris)],
            )
        return run_id

    def next_pending(self, run_id: UUID) -> str | None:
        with self._database.connection() as conn:
            row = conn.execute(
                "select uri from ingest_files where ingest_run_id = %s and status = 'pending' "
                "order by uri limit 1",
                [run_id],
            ).fetchone()
        return row["uri"] if row else None

    def mark(self, run_id: UUID, uri: str, outcome: FileOutcome) -> None:
        with self._database.connection() as conn:
            conn.execute(
                "update ingest_files set status = %s, reason = %s, merged_into = %s, "
                "source_id = (select id from sources where uri = %s), finished_at = now() "
                "where ingest_run_id = %s and uri = %s",
                [outcome.status, outcome.reason, list(outcome.merged_into), uri, run_id, uri],
            )

    def close(
        self, run_id: UUID, *, chunks: int, reused: int, computed: int
    ) -> dict[FileStatus, int]:
        with self._database.connection() as conn:
            conn.execute(
                "update ingest_runs set ended_at = now(), chunks_written = %s, "
                "embeddings_reused = %s, embeddings_computed = %s, "
                f"status = (select coalesce({_FINAL_STATUS}, 'succeeded') from ingest_files "
                "where ingest_run_id = %s) where id = %s",
                [chunks, reused, computed, run_id, run_id],
            )
        return self._counts(run_id)

    def vanished(self, run_id: UUID, folder: str | None = None) -> list[str]:
        with self._database.connection() as conn:
            rows = conn.execute(
                "select s.uri from sources s "
                "join ingest_runs wrote on wrote.id = s.last_ingest_run_id "
                "join ingest_runs this on this.id = %(run)s "
                "and (this.target = wrote.target or starts_with(s.uri, %(folder)s::text)) "
                "where not exists (select from ingest_files f "
                "where f.ingest_run_id = this.id and f.uri = s.uri) order by s.uri",
                {"run": run_id, "folder": folder},
            ).fetchall()
        return [row["uri"] for row in rows]

    def failures(self, run_id: UUID) -> dict[str, str]:
        with self._database.connection() as conn:
            rows = conn.execute(
                "select uri, coalesce(reason, 'failed') as reason from ingest_files "
                "where ingest_run_id = %s and status = 'failed' order by uri",
                [run_id],
            ).fetchall()
        return {row["uri"]: row["reason"] for row in rows}

    def completeness(self, target: str, on_disk: Sequence[str]) -> CompletenessReport:
        with self._database.connection() as conn:
            run = conn.execute(
                "select id, files_scanned from ingest_runs where target = %s "
                "order by started_at desc limit 1",
                [target],
            ).fetchone()
            if run is None:
                problem = f"{target} was never ingested"
                return CompletenessReport(files_scanned=0, by_status={}, problems=(problem,))
            rows = conn.execute(
                _PROBLEMS, {"run_id": run["id"], "on_disk": list(on_disk)}
            ).fetchall()
        return CompletenessReport(
            files_scanned=run["files_scanned"],
            by_status=self._counts(run["id"]),
            problems=tuple(f"{row['uri']}: {row['problem']}" for row in rows if row["problem"]),
        )

    def _counts(self, run_id: UUID) -> dict[FileStatus, int]:
        with self._database.connection() as conn:
            rows = conn.execute(
                "select status, count(*) as n from ingest_files where ingest_run_id = %s "
                "group by status order by status",
                [run_id],
            ).fetchall()
        return {FileStatus(row["status"]): row["n"] for row in rows}
