"""The server as Claude Code uses it: a real process, spoken to over stdin and stdout."""

import json
import os
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest
from mcp import Client, StdioServerParameters, stdio_client

from rag.entrypoints.cli import main

HOST_INBOX = "/Users/x/aiven-rag-mcp/inbox"
type Connect = Callable[[], Client]
COMMAND = [sys.executable, "-m", "rag.entrypoints.cli", "mcp"]


@pytest.fixture
def environment(database_url: str, model_dir: Path, tmp_path: Path) -> dict[str, str]:
    for name in ("docs", "inbox"):
        (tmp_path / name).mkdir()
    (tmp_path / "inbox/note.md").write_text("# Team\n\nThe on-call phone is in drawer 7.\n")
    return {
        "PATH": os.environ["PATH"],
        "DATABASE_URL": database_url,
        "MODEL_DIR": str(model_dir.resolve()),
        "LOG_DIR": str(tmp_path / "logs"),
        "DOCS_DIR": str(tmp_path / "docs"),
        "INBOX_DIR": str(tmp_path / "inbox"),
        "HOST_INBOX_PATH": HOST_INBOX,
    }


@pytest.fixture
def connect(environment: dict[str, str]) -> Connect:
    server = StdioServerParameters(command=COMMAND[0], args=COMMAND[1:], env=environment)
    return lambda: Client(stdio_client(server))


async def call(client: Client, tool: str, **arguments: object) -> dict[str, Any]:
    result = await client.call_tool(tool, arguments)
    assert not result.is_error, result.content
    assert result.structured_content is not None
    return dict(result.structured_content)


async def error(client: Client, tool: str, **arguments: object) -> str:
    result = await client.call_tool(tool, arguments)
    assert result.is_error
    return str(getattr(result.content[0], "text", ""))


async def test_lists_exactly_four_tools_with_descriptions(connect: Connect) -> None:
    async with connect() as client:
        tools = (await client.list_tools()).tools
        assert sorted(tool.name for tool in tools) == [
            "get_source",
            "ingest",
            "list_sources",
            "search",
        ]
        assert all(tool.description for tool in tools)


async def test_ingest_text_then_search_finds_it_with_its_source(connect: Connect) -> None:
    async with connect() as client:
        reply = await call(client, "ingest", text="Deploys stop on Friday at noon.", name="rules")
        assert (reply["indexed"], reply["chunks_written"]) == (1, 1)
        assert reply["sources"] == ["text:rules"]
        found = await call(client, "search", query="when do deploys stop?")
        best = found["passages"][0]
        assert (best["source"], best["text"]) == ("text:rules", "Deploys stop on Friday at noon.")
        again = await call(client, "ingest", text="Deploys stop on Friday at noon.", name="rules")
        assert (again["indexed"], again["unchanged"]) == (0, 1)


async def test_search_right_after_start_waits_for_the_model(connect: Connect) -> None:
    async with connect() as client:
        reply = await call(client, "search", query="anything")
        assert reply["passages"] == []
        assert "index is empty" in reply["note"]


async def test_inbox_file_by_its_path_on_the_host(connect: Connect) -> None:
    async with connect() as client:
        reply = await call(client, "ingest", path=f"{HOST_INBOX}/note.md")
        assert reply["sources"] == ["inbox/note.md"]


async def test_path_error_tells_claude_what_to_do(connect: Connect) -> None:
    async with connect() as client:
        text = await error(client, "ingest", path="/Users/x/Desktop/notes.md")
        assert HOST_INBOX in text
        assert "inbox/notes.md" in text


async def test_file_that_cannot_be_read_is_an_error_with_its_reason(
    connect: Connect, tmp_path: Path
) -> None:
    async with connect() as client:
        (tmp_path / "inbox/broken.pdf").write_text("not a pdf")
        assert "could not be read" in await error(client, "ingest", path="broken.pdf")


async def test_wrong_arguments_are_explained(connect: Connect) -> None:
    async with connect() as client:
        both = await error(client, "ingest", text="a", name="b", path="c.md")
        assert "exactly one of text, path or url" in both
        assert "needs a name" in await error(client, "ingest", text="a")
        assert "query is empty" in await error(client, "search", query="  ")


async def test_unexpected_error_is_short_and_logged(
    connect: Connect, db: psycopg.Connection, tmp_path: Path
) -> None:
    async with connect() as client:
        db.execute("alter table chunks rename column embedding to broken")
        try:
            text = await error(client, "search", query="anything")
        finally:
            db.execute("alter table chunks rename column broken to embedding")
        assert "internal error" in text
        assert "embedding" not in text
        assert "UndefinedColumn" in (tmp_path / "logs/mcp.log").read_text()


async def test_list_sources_pages_through_everything_once(connect: Connect) -> None:
    async with connect() as client:
        for number in range(5):
            await call(client, "ingest", text=f"text {number}", name=f"n{number}")
        seen: list[str] = []
        cursor = None
        while True:
            page = await call(client, "list_sources", limit=2, cursor=cursor)
            seen += [item["uri"] for item in page["sources"]]
            cursor = page["next_cursor"]
            if cursor is None:
                break
        assert page["totals"] == {"user": 5}
        assert seen == [f"text:n{number}" for number in range(5)]


async def test_get_source_around_a_chunk_contains_the_passage(connect: Connect) -> None:
    async with connect() as client:
        text = "\n\n".join(f"## Part {number}\n\nBody {number}." for number in range(200))
        await call(client, "ingest", text=text, name="long")
        found = await call(client, "search", query="Part 120 Body 120", top_k=1)
        passage = found["passages"][0]
        reply = await call(
            client, "get_source", uri="text:long", around_chunk=passage["chunk_id"], max_chars=300
        )
        assert passage["text"] in reply["text"]
        assert len(reply["text"]) <= 300
        assert "list_sources" in await error(client, "get_source", uri="nothing")


@pytest.fixture
def raw_lines(environment: dict[str, str]) -> Iterator[list[str]]:
    start = {
        "protocolVersion": "2025-06-18", "capabilities": {},
        "clientInfo": {"name": "t", "version": "1"},
    }  # fmt: skip
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": start},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
         "params": {"name": "search", "arguments": {"query": "x"}}},
    ]  # fmt: skip
    process = subprocess.Popen(
        COMMAND, env=environment, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )  # fmt: skip
    assert process.stdin
    assert process.stdout
    process.stdin.write("".join(json.dumps(message) + "\n" for message in messages))
    process.stdin.flush()
    lines = [process.stdout.readline(), process.stdout.readline()]
    process.stdin.close()
    lines += process.stdout.readlines()
    assert process.wait(timeout=10) == 0
    yield lines


def test_every_stdout_line_is_protocol_and_the_process_ends_with_its_client(
    raw_lines: list[str],
) -> None:
    assert [json.loads(line)["id"] for line in raw_lines] == [1, 2]


def test_index_of_another_model_is_refused(
    environment: dict[str, str], db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    db.execute("insert into index_meta values (true, 'other', '1', 384)")
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    assert main(["search", "x"]) == 1
    assert "rag reindex" in capsys.readouterr().err


async def test_document_without_text_is_an_error(connect: Connect) -> None:
    async with connect() as client:
        assert "no text" in await error(client, "ingest", text="# Only a title", name="t")
