"""Proof that chunking lost nothing: how much of a document's text is in no chunk."""

import re
from collections.abc import Sequence

from rag.domain.types import Chunk, ParsedDocument

_RULE = re.compile(r"""^\s*([=\-~^"'*+#.`:_])\1+\s*$""")


def _visible(text: str) -> int:
    return len("".join(text.split()))


def _beyond_one_heading(gap: str) -> int:
    """Text between two sections should be one heading, perhaps with lines around it."""
    lines = [line for line in gap.split("\n") if line.strip() and not _RULE.match(line)]
    return _visible("".join(lines[1:]))


def uncovered_chars(document: ParsedDocument, chunks: Sequence[Chunk]) -> int:
    """Visible characters in no chunk. Headings do not count: chunks carry them as a path."""
    text = document.text
    lost = 0
    position = 0
    for section in document.sections:
        lost += _beyond_one_heading(text[position : section.char_start])
        position = section.char_end
    lost += _visible(text[position:])
    spans = sorted((chunk.char_start, chunk.char_end) for chunk in chunks)
    for section in document.sections:
        position = section.char_start
        for start, end in spans:
            if end <= position:
                continue
            if start >= section.char_end:
                break
            lost += _visible(text[position : max(start, position)])
            position = end
        lost += _visible(text[position : section.char_end])
    return lost
