"""Turn an RST file into the page a reader sees: includes expanded, variables filled in,
comments removed. Remembers which file every part of the text came from."""

import posixpath
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from rag.infrastructure.parsers.rst_markup import strip_markup

type Reader = Callable[[str], str | None]

_INCLUDE = re.compile(r"^(\s*)\.\.\s+(include|literalinclude)::\s*(\S+)\s*$")
_OPTION = re.compile(r"^\s+:[\w-]+:")
_DEFINITION = re.compile(r"^\s*\.\.\s+\|([^|]+)\|\s+(\w+)::\s*(.*)$")
_VISIBLE = re.compile(r"^\.\.\s+(\[[^\]]+\]|[\w-]+::)")
_SITE_LIST = re.compile(r"^\s*\.\.\s+(tableofcontents|contents)::")
"""The website puts a list of links here; the file itself says nothing."""
_EPILOG = re.compile(r'rst_epilog\s*=\s*"""(.*?)"""', re.DOTALL)
_MAX_DEPTH = 5


@dataclass(frozen=True)
class OriginSpan:
    char_start: int
    char_end: int
    path: str


@dataclass(frozen=True)
class ResolvedText:
    text: str
    origins: tuple[OriginSpan, ...]
    included: frozenset[str]
    warnings: tuple[str, ...]


type Line = tuple[str, str]
"""Text and the file it came from."""


@dataclass
class _Expander:
    read: Reader
    included: set[str] = field(default_factory=set)
    warnings: list[str] = field(default_factory=list)

    def expand(self, uri: str, text: str, stack: tuple[str, ...]) -> Iterable[Line]:
        in_options = False
        for line in text.replace("\r\n", "\n").split("\n"):
            if in_options and _OPTION.match(line):
                continue
            in_options = False
            match = _INCLUDE.match(line)
            if not match:
                yield line, uri
                continue
            in_options = True
            yield from self._include(uri, match[1], match[2], match[3], stack)

    def _include(
        self, uri: str, indent: str, kind: str, name: str, stack: tuple[str, ...]
    ) -> Iterable[Line]:
        folder = "" if name.startswith("/") else posixpath.dirname(uri)
        target = posixpath.normpath(posixpath.join(folder, name.lstrip("/")))
        if target in stack:
            self.warnings.append(f"{uri}: include cycle: {target}")
            return
        text = None if target.startswith("..") else self.read(target)
        if text is None:
            self.warnings.append(f"{uri}: include not found: {target}")
            return
        self.included.add(target)
        if kind == "literalinclude":
            for line in text.split("\n"):
                yield (f"{indent}    {line}" if line.strip() else "", target)
            return
        for line, origin in self.expand(target, text, (*stack, target)):
            yield (indent + line if line.strip() else "", origin)


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def _drop_hidden(lines: list[Line]) -> tuple[list[Line], dict[str, str]]:
    """Remove comments, link targets, site lists and variables; return the variables."""
    kept: list[Line] = []
    variables: dict[str, str] = {}
    hidden_by: int | None = None
    for line, origin in lines:
        if hidden_by is not None:
            if not line.strip() or _indent(line) > hidden_by:
                continue
            hidden_by = None
        definition = _DEFINITION.match(line)
        if definition:
            name, kind, value = definition.groups()
            variables[name] = strip_markup(value).strip() if kind == "replace" else ""
            hidden_by = _indent(line)
        elif _SITE_LIST.match(line):
            hidden_by = _indent(line)
        elif line.rstrip() == ".." or (line.startswith(".. ") and not _VISIBLE.match(line)):
            hidden_by = 0
        else:
            kept.append((line, origin))
    return kept, variables


def _fill(line: str, variables: dict[str, str], pattern: re.Pattern[str] | None) -> str:
    if pattern is None or "|" not in line:
        return line
    for _ in range(_MAX_DEPTH):
        filled = pattern.sub(lambda match: variables[match[1]], line)
        if filled == line:
            break
        line = filled
    return line


def _site_variables(read: Reader) -> dict[str, str]:
    epilog = _EPILOG.search(read("conf.py") or "")
    if not epilog:
        return {}
    return _drop_hidden([(line, "conf.py") for line in epilog[1].split("\n")])[1]


def _join(lines: list[Line]) -> tuple[str, tuple[OriginSpan, ...]]:
    spans: list[OriginSpan] = []
    position = 0
    for index, (line, origin) in enumerate(lines):
        end = position + len(line) + (index < len(lines) - 1)
        if spans and spans[-1].path == origin:
            spans[-1] = OriginSpan(spans[-1].char_start, end, origin)
        else:
            spans.append(OriginSpan(position, end, origin))
        position = end
    return "\n".join(line for line, _ in lines), tuple(spans)


def resolve(uri: str, text: str, read: Reader) -> ResolvedText:
    expander = _Expander(read)
    lines, variables = _drop_hidden(list(expander.expand(uri, text, (uri,))))
    variables = _site_variables(read) | variables
    names = "|".join(re.escape(name) for name in sorted(variables, key=len, reverse=True))
    pattern = re.compile(rf"\|({names})\|") if names else None
    joined, origins = _join([(_fill(line, variables, pattern), origin) for line, origin in lines])
    return ResolvedText(joined, origins, frozenset(expander.included), tuple(expander.warnings))
