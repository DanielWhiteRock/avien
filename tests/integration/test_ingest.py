import signal
import subprocess
import sys
import time
from pathlib import Path

import psycopg
import pytest

from rag.domain.errors import TargetNotVisible
from rag.domain.ingest_types import FileStatus, IngestTarget
from rag.infrastructure.postgres.pool import Database
from tests.fakes import HashEmbedder
from tests.integration.world import World

INDEXED, UNCHANGED = FileStatus.INDEXED, FileStatus.UNCHANGED
MERGED, EMPTY, FAILED = FileStatus.MERGED, FileStatus.EMPTY, FileStatus.FAILED


@pytest.fixture
def embedder() -> HashEmbedder:
    return HashEmbedder()


@pytest.fixture
def world(database: Database, tmp_path: Path, embedder: HashEmbedder) -> World:
    world = World.create(database, tmp_path, embedder)
    world.write("docs/docs/kafka.rst", "Kafka\n=====\n\n.. include:: /includes/limits.rst\n")
    world.write("docs/docs/mysql.rst", "MySQL\n=====\n\nUses SQL.\n\nBackup\n------\n\nDaily.\n")
    world.write("docs/includes/limits.rst", "Five topics.\n")
    world.write("docs/README.md", "# Docs\n\nHow to build.\n")
    return world


def uris(db: psycopg.Connection) -> list[str]:
    return [row[0] for row in db.execute("select uri from sources order by uri")]


def test_folder_is_indexed_and_complete(world: World, db: psycopg.Connection) -> None:
    summary = world.ingest(world.docs)
    assert summary.by_status == {INDEXED: 3, MERGED: 1}
    assert summary.chunks_written == 4
    assert summary.failures == {}
    assert uris(db) == ["README.md", "docs/kafka.rst", "docs/mysql.rst"]
    assert world.complete()


def test_included_file_is_merged_into_its_pages(world: World, db: psycopg.Connection) -> None:
    world.ingest(world.docs)
    row = db.execute("select merged_into from ingest_files where uri = 'includes/limits.rst'")
    assert row.fetchone() == (["docs/kafka.rst"],)
    found = db.execute("select uri, origin_path from chunks c join sources s on s.id = source_id "
                       "where c.content like '%Five topics%'")  # fmt: skip
    assert found.fetchall() == [("docs/kafka.rst", "includes/limits.rst")]


def test_page_that_becomes_an_include_loses_its_own_source(
    world: World, db: psycopg.Connection
) -> None:
    world.ingest(world.docs)
    world.write("docs/README.md", "# Docs\n\nHow to build.\n\n")
    world.write("docs/docs/all.rst", "All\n===\n\n.. include:: /docs/mysql.rst\n")
    assert world.ingest(world.docs).by_status[MERGED] == 2
    assert "docs/mysql.rst" not in uris(db)


def test_second_run_writes_nothing(world: World, embedder: HashEmbedder) -> None:
    world.ingest(world.docs)
    embedder.embedded.clear()
    summary = world.ingest(world.docs)
    assert summary.by_status == {UNCHANGED: 3, MERGED: 1}
    assert (summary.chunks_written, embedder.embedded) == (0, [])
    assert world.complete()


def test_edited_document_replaces_old_text_and_embeds_only_new_chunks(
    world: World, db: psycopg.Connection, embedder: HashEmbedder
) -> None:
    world.ingest(world.docs)
    embedder.embedded.clear()
    world.write("docs/docs/mysql.rst", "MySQL\n=====\n\nUses SQL.\n\nBackup\n------\n\nHourly.\n")
    summary = world.ingest(world.docs)
    assert summary.by_status == {INDEXED: 1, UNCHANGED: 2, MERGED: 1}
    assert (summary.embeddings_reused, summary.embeddings_computed) == (1, 1)
    assert embedder.embedded == ["MySQL > Backup\n\nHourly."]
    texts = [row[0] for row in db.execute("select content from chunks")]
    assert "Hourly." in texts
    assert "Daily." not in texts


def test_changed_include_updates_the_page_that_shows_it(
    world: World, db: psycopg.Connection
) -> None:
    world.ingest(world.docs)
    world.write("docs/includes/limits.rst", "Nine topics.\n")
    assert world.ingest(world.docs).by_status[INDEXED] == 1
    assert db.execute("select 1 from chunks where content = 'Nine topics.'").fetchone()


def test_deleted_file_leaves_the_index(world: World, db: psycopg.Connection) -> None:
    world.write("inbox/mine.md", "my own")
    world.ingest("inbox/mine.md")
    world.ingest(world.docs)
    (world.folder / "docs/docs/mysql.rst").unlink()
    assert world.ingest(world.docs).removed == ("docs/mysql.rst",)
    assert uris(db) == ["README.md", "docs/kafka.rst", "inbox/mine.md"]
    assert world.complete()


def test_new_chunker_version_reprocesses_unchanged_files(
    world: World, embedder: HashEmbedder
) -> None:
    world.ingest(world.docs)
    embedder.embedded.clear()
    assert world.ingest(world.docs, version=2).by_status[INDEXED] == 3
    assert embedder.embedded == []


def test_one_bad_file_is_failed_and_the_rest_are_indexed(
    world: World, db: psycopg.Connection
) -> None:
    world.write("docs/docs/big.rst", "x" * 10_001)
    world.write("inbox/ok.md", "fine")
    world.write("inbox/broken.pdf", "not a pdf")
    summary = world.ingest(world.docs)
    assert summary.by_status[FAILED] == 1
    assert "10,001 bytes" in summary.failures["docs/big.rst"]
    assert not world.complete()
    inbox = world.ingest("inbox")
    assert inbox.by_status == {INDEXED: 1, FAILED: 1}
    assert "could not be read" in inbox.failures["inbox/broken.pdf"]
    assert "inbox/ok.md" in uris(db)


def test_failed_update_keeps_the_last_good_version(world: World, db: psycopg.Connection) -> None:
    world.ingest(world.docs)
    world.write("docs/docs/mysql.rst", "x" * 10_001)
    assert world.ingest(world.docs).by_status[FAILED] == 1
    assert "docs/mysql.rst" in uris(db)


def test_file_without_text_is_empty_with_a_reason(world: World, db: psycopg.Connection) -> None:
    world.write("docs/docs/blank.rst", "Only a heading\n==============\n")
    assert world.ingest(world.docs).by_status[EMPTY] == 1
    row = db.execute("select reason from ingest_files where status = 'empty'").fetchone()
    assert row == ("no text besides headings",)
    assert world.complete()


def test_text_is_ingested_under_its_name(world: World, db: psycopg.Connection) -> None:
    target = IngestTarget(text="# Rules\n\nNo deploys on Friday.", name="team rules")
    summary = world.ingest(target)
    assert summary.uris == ("text:team rules",)
    changed = IngestTarget(text="Deploys are fine.", name="team rules")
    world.ingest(changed)
    assert [row[0] for row in db.execute("select content from chunks")] == ["Deploys are fine."]


def test_target_that_cannot_be_opened_leaves_no_run(world: World, db: psycopg.Connection) -> None:
    with pytest.raises(TargetNotVisible):
        world.ingest("inbox/none.md")
    assert db.execute("select count(*) from ingest_runs").fetchone() == (0,)


SLOW_INGEST = """
import sys, time
from pathlib import Path
from rag.infrastructure.postgres.pool import Database
from tests.fakes import HashEmbedder
from tests.integration.world import World

class Slow(HashEmbedder):
    def embed_passages(self, texts):
        time.sleep(0.3)
        return super().embed_passages(texts)

with Database(sys.argv[1]) as database:
    world = World.create(database, Path(sys.argv[2]), Slow())
    world.ingest(world.docs)
"""


def test_killed_run_continues_and_completes(
    world: World, db: psycopg.Connection, database_url: str
) -> None:
    for number in range(20):
        world.write(f"docs/docs/page{number}.rst", f"Page {number}\n=======\n\nText {number}.\n")
    process = subprocess.Popen([sys.executable, "-c", SLOW_INGEST, database_url, str(world.folder)])
    deadline = time.monotonic() + 30
    while len(uris(db)) < 3 and time.monotonic() < deadline:
        time.sleep(0.05)
    process.send_signal(signal.SIGKILL)
    process.wait()
    done = len(uris(db))
    assert 3 <= done < 23
    assert not world.complete()
    summary = world.ingest(world.docs)
    assert summary.by_status[UNCHANGED] == done
    assert len(uris(db)) == 23
    assert world.complete()
    assert db.execute("select count(*) from ingest_runs").fetchone() == (1,)


def test_file_deleted_after_its_own_ingest_leaves_with_its_folder(world: World) -> None:
    world.write("inbox/team/a.md", "# A\nAlpha")
    world.write("inbox/team/b.md", "# B\nBeta")
    world.write("inbox/other.md", "# O\nOther")
    for target in ("inbox", "inbox/team/a.md"):
        world.ingest(target)
    (world.folder / "inbox/team/a.md").unlink()
    (world.folder / "inbox/other.md").unlink()
    assert world.ingest("/host/inbox/team").removed == ("inbox/team/a.md",)
    assert world.ingest("inbox").removed == ("inbox/other.md",)


def test_document_without_text_is_not_named_as_a_source(world: World) -> None:
    world.write("inbox/a.md", "# A\nAlpha")
    world.write("inbox/empty.md", "")
    assert world.ingest("inbox").uris == ("inbox/a.md",)
