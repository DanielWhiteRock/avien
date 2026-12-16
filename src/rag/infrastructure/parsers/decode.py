"""Bytes to text, whatever the editor that wrote them."""

import codecs
from contextlib import suppress

_MARKS = (
    (codecs.BOM_UTF8, "utf-8"),
    (codecs.BOM_UTF16_LE, "utf-16-le"),
    (codecs.BOM_UTF16_BE, "utf-16-be"),
)


def _to_text(data: bytes, declared: str | None) -> str:
    for mark, encoding in _MARKS:
        if data.startswith(mark):
            return data[len(mark) :].decode(encoding, errors="replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        if declared:
            with suppress(LookupError, UnicodeDecodeError):
                return data.decode(declared)
        return data.decode("cp1252", errors="replace")


def decode(data: bytes, declared: str | None = None) -> str:
    """Text with `\\n` line endings and without NUL, which Postgres cannot store."""
    return _to_text(data, declared).replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
