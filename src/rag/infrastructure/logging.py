"""JSON logs: one line per event, to standard error and a file. Never to standard output,
which belongs to the MCP protocol."""

import logging
import sys
from datetime import UTC, datetime
from logging.handlers import WatchedFileHandler
from pathlib import Path

import structlog
from structlog.types import EventDict, Processor, WrappedLogger


def _process_name(name: str) -> Processor:
    def add(_: WrappedLogger, __: str, event: EventDict) -> EventDict:
        event["process"] = name
        return event

    return add


def _event_time(_: WrappedLogger, __: str, event: EventDict) -> EventDict:
    """When it happened, not when a handler wrote it: both outputs then agree."""
    event["timestamp"] = datetime.fromtimestamp(event["_record"].created, UTC).isoformat()
    return event


def _file_handler(process: str, log_dir: Path) -> logging.Handler | None:
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        return WatchedFileHandler(log_dir / f"{process}.log", encoding="utf-8")
    except OSError:
        return None


def configure_logging(process: str, log_dir: Path, level: int = logging.INFO) -> None:
    """Send every standard-library log record through one JSON formatter."""
    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=[
            structlog.stdlib.add_log_level,
            structlog.stdlib.ExtraAdder(),
            _event_time,
        ],
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            _process_name(process),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(ensure_ascii=False),
        ],
    )
    root = logging.getLogger()
    for old in list(root.handlers):
        root.removeHandler(old)
    file_handler = _file_handler(process, log_dir)
    for handler in (logging.StreamHandler(sys.stderr), file_handler):
        if handler is not None:
            handler.setFormatter(formatter)
            root.addHandler(handler)
    root.setLevel(level)
    if file_handler is None:
        logging.getLogger(__name__).warning("log file not writable", extra={"folder": str(log_dir)})
