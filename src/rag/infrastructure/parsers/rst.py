"""RST pages to sections. Line-based on purpose: the docs use custom directives that the
standard parser rejects, and it would not keep text offsets."""

import re
from bisect import bisect_right
from dataclasses import dataclass
from pathlib import PurePosixPath

from rag.domain.types import MediaType, ParsedDocument, RawDocument, Section
from rag.infrastructure.parsers.rst_markup import strip_inline, strip_markup
from rag.infrastructure.parsers.rst_resolver import OriginSpan, Reader, resolve

__all__ = ["RstParser", "strip_markup"]

_RULE = re.compile(r"""^([=\-~^"'*+#.`:_])\1+\s*$""")
_FIELD = re.compile(r"^:[\w-]+:(\s|$)")


@dataclass(frozen=True)
class _Heading:
    title: str
    style: tuple[str, bool]
    """Underline character, and whether there is a line above too."""
    start: int
    body: int
    """Offsets of the heading's first line and of the text after it."""


def _is_rule(line: str, title: str) -> bool:
    return bool(_RULE.match(line)) and len(line.rstrip()) >= min(4, len(title))


def _is_title(line: str) -> bool:
    return bool(line.strip()) and not line[0].isspace() and not _RULE.match(line)


def _find_headings(text: str) -> list[_Heading]:
    lines = text.split("\n")
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line) + 1)
    found: list[_Heading] = []
    index = 0
    while index < len(lines) - 1:
        line, below = lines[index], lines[index + 1]
        free = index == 0 or not lines[index - 1].strip()
        third = lines[index + 2] if index + 2 < len(lines) else ""
        overlined = _RULE.match(line) and _is_title(below.lstrip())
        if overlined and _is_rule(third, below.strip()) and third[0] == line[0]:
            end = min(starts[index + 3], len(text))
            found.append(_Heading(below.strip(), (line[0], True), starts[index], end))
            index += 3
            continue
        if free and _is_title(line) and _is_rule(below, line.strip()):
            end = min(starts[index + 2], len(text))
            found.append(_Heading(line.strip(), (below[0], False), starts[index], end))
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


def _name_from(uri: str) -> str:
    return PurePosixPath(uri).stem.replace("-", " ").replace("_", " ")


def _origin_at(origins: tuple[OriginSpan, ...], position: int) -> str:
    index = bisect_right([origin.char_start for origin in origins], position) - 1
    return origins[max(index, 0)].path


class RstParser:
    media_types = frozenset({MediaType.RST})

    def __init__(self, read: Reader) -> None:
        self._read = read

    def parse(self, document: RawDocument) -> ParsedDocument:
        resolved = resolve(document.uri, document.data.decode(), self._read)
        text = _drop_page_fields(resolved.text)
        headings = _find_headings(text)
        title = strip_inline(headings[0].title) if headings else _name_from(document.uri)
        sections: list[Section] = []

        def add(path: tuple[str, ...], start: int, end: int) -> None:
            body = text[start:end]
            first = start + len(body) - len(body.lstrip())
            origin = _origin_at(resolved.origins, min(first, max(start, end - 1)))
            sections.append(
                Section(heading_path=path, char_start=start, char_end=end, origin_path=origin)
            )

        before = headings[0].start if headings else len(text)
        if text[:before].strip():
            add((title,), 0, before)
        styles: list[tuple[str, bool]] = []
        path: list[str] = []
        for index, heading in enumerate(headings):
            if heading.style not in styles:
                styles.append(heading.style)
            level = styles.index(heading.style)
            path = [*path[:level], strip_inline(heading.title)]
            if path[0] != title:
                path = [title, *path]
            end = headings[index + 1].start if index + 1 < len(headings) else len(text)
            add(tuple(path), heading.body, end)
        return ParsedDocument(
            title=title, text=text, sections=tuple(sections),
            included=resolved.included, warnings=resolved.warnings,
        )  # fmt: skip
