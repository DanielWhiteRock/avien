"""RST pages to sections. Line-based on purpose: the docs use custom directives that the
standard parser rejects, and it would not keep text offsets."""

import re
from bisect import bisect_right

from rag.domain.types import MediaType, ParsedDocument, RawDocument
from rag.infrastructure.parsers.decode import decode
from rag.infrastructure.parsers.rst_markup import strip_inline, strip_markup
from rag.infrastructure.parsers.rst_resolver import OriginSpan, Reader, resolve
from rag.infrastructure.parsers.sections import Heading, build_sections, name_from

__all__ = ["RstParser", "strip_markup"]

_RULE = re.compile(r"""^([=\-~^"'*+#.`:_])\1+\s*$""")
_FIELD = re.compile(r"^:[\w-]+:(\s|$)")


type _Style = tuple[str, bool]
"""Underline character, and whether there is a line above too."""


def _is_rule(line: str, title: str) -> bool:
    return bool(_RULE.match(line)) and len(line.rstrip()) >= min(4, len(title))


def _is_title(line: str) -> bool:
    return bool(line.strip()) and not line[0].isspace() and not _RULE.match(line)


def _find_headings(text: str) -> list[Heading]:
    lines = text.split("\n")
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line) + 1)
    found: list[Heading] = []
    index = 0
    styles: list[_Style] = []

    def level(style: _Style) -> int:
        """RST gives no symbol a fixed level: order of first use decides."""
        if style not in styles:
            styles.append(style)
        return styles.index(style)

    while index < len(lines) - 1:
        line, below = lines[index], lines[index + 1]
        free = index == 0 or not lines[index - 1].strip()
        third = lines[index + 2] if index + 2 < len(lines) else ""
        overlined = _RULE.match(line) and _is_title(below.lstrip())
        if overlined and _is_rule(third, below.strip()) and third[0] == line[0]:
            end = min(starts[index + 3], len(text))
            found.append(
                Heading(strip_inline(below.strip()), level((line[0], True)), starts[index], end)
            )
            index += 3
            continue
        if free and _is_title(line) and _is_rule(below, line.strip()):
            end = min(starts[index + 2], len(text))
            found.append(
                Heading(strip_inline(line.strip()), level((below[0], False)), starts[index], end)
            )
            index += 2
            continue
        index += 1
    return found


def _drop_page_fields(text: str) -> str:
    """Blank out metadata such as `:orphan:` at the top, keeping every offset."""
    lines = text.split("\n")
    for index, line in enumerate(lines):
        if _FIELD.match(line):
            lines[index] = " " * len(line)
        elif line.strip():
            break
    return "\n".join(lines)


def _origin_at(origins: tuple[OriginSpan, ...], position: int) -> str:
    index = bisect_right([origin.char_start for origin in origins], position) - 1
    return origins[max(index, 0)].path


class RstParser:
    media_types = frozenset({MediaType.RST})

    def __init__(self, read: Reader) -> None:
        self._read = read

    def parse(self, document: RawDocument) -> ParsedDocument:
        resolved = resolve(document.uri, decode(document.data), self._read)
        text = _drop_page_fields(resolved.text)
        headings = _find_headings(text)
        title = headings[0].title if headings else name_from(document.uri)
        sections = build_sections(
            text, title, headings, lambda position: _origin_at(resolved.origins, position)
        )
        return ParsedDocument(
            title=title,
            text=text,
            sections=sections,
            included=resolved.included,
            warnings=resolved.warnings,
        )
