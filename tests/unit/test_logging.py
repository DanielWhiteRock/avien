import json
import logging
from pathlib import Path

import pytest

from rag.infrastructure.logging import configure_logging


def test_logs_go_to_stderr_and_file_never_stdout(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    configure_logging("mcp", tmp_path)
    logging.getLogger("rag.test").info("source written", extra={"uri": "a.md", "chunks": 3})
    captured = capsys.readouterr()
    assert captured.out == ""
    line = json.loads((tmp_path / "mcp.log").read_text())
    assert json.loads(captured.err) == line
    assert (line["event"], line["uri"], line["chunks"]) == ("source written", "a.md", 3)
    assert (line["level"], line["process"]) == ("info", "mcp")
    assert "timestamp" in line


def test_exception_is_one_json_line(tmp_path: Path) -> None:
    configure_logging("mcp", tmp_path)
    try:
        raise ValueError("boom")
    except ValueError:
        logging.getLogger("rag.test").exception("tool failed")
    lines = (tmp_path / "mcp.log").read_text().splitlines()
    assert len(lines) == 1
    assert "ValueError: boom" in json.loads(lines[0])["exception"]


def test_unwritable_log_folder_does_not_stop_the_process(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("")
    configure_logging("mcp", blocker / "logs")
    logging.getLogger("rag.test").warning("still here")
    assert "still here" in capsys.readouterr().err
