"""Markdown to sections."""

import re

from rag.domain.types import MediaType, ParsedDocument, RawDocument
from rag.infrastructure.parsers.decode import decode
from rag.infrastructure.parsers.sections import Heading, build_sections, name_from

# Only when a field follows: a line of dashes is also a way to draw a rule.
_FRONT_MATTER = re.compile(r"\A---\n((?:#.*\n)*[\w-]+[ \t]*:.*?)\n---[ \t]*(\n|\Z)", re.DOTALL)
_FRONT_TITLE = re.compile(r"^title:[ \t]*(.+?)[ \t]*(?:\n|\Z)", re.MULTILINE)
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_ATX = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$")
_SETEXT = re.compile(r"^ {0,3}(=+|-+)[ \t]*$")
# The limits keep odd input, such as thousands of open brackets, from taking minutes.
_IMAGE = re.compile(r"!\[([^\]]{0,500})\]\([^)]{0,2000}\)")
_LINK = re.compile(r"\[([^\]]{1,500})\]\([^)]{0,2000}\)")
_CODE = re.compile(r"`{1,9}([^`]+)`{1,9}")
_BOLD = re.compile(r"(\*\*|__)(?=\S)(.{1,1000}?)(?<=\S)\1")
_ITALIC = re.compile(r"(?<![\w*])\*(\S(?:[^*\n]*?\S)?)\*(?![\w*])")


def _strip_inline(line: str) -> str:
    for pattern, group in ((_IMAGE, 1), (_LINK, 1), (_CODE, 1), (_BOLD, 2), (_ITALIC, 1)):
        line = pattern.sub(rf"\{group}", line)
    return line


def strip_markdown(text: str) -> str:
    """The words a reader sees; code is kept, its fences are not."""
    lines: list[str] = []
    fence = ""
    for line in text.split("\n"):
        mark = _FENCE.match(line)
        if mark and (not fence or _closes(line, fence)):
            fence = "" if fence else mark[1]
            continue
        lines.append(line if fence else _strip_inline(line))
    return "\n".join(lines)


def _closes(line: str, fence: str) -> bool:
    return line.strip().startswith(fence) and not line.strip().strip(fence[0])


def _find_headings(text: str) -> list[Heading]:
    found: list[Heading] = []
    lines = text.split("\n")
    position = 0
    fence = ""
    for index, line in enumerate(lines):
        start, position = position, min(position + len(line) + 1, len(text))
        mark = _FENCE.match(line)
        if fence:
            fence = "" if _closes(line, fence) else fence
            continue
        if mark:
            fence = mark[1]
            continue
        atx = _ATX.match(line)
        if atx and atx[2]:
            found.append(Heading(_strip_inline(atx[2]), len(atx[1]), start, position))
            continue
        above = lines[index - 1] if index else ""
        alone = index < 2 or not lines[index - 2].strip()
        setext = _SETEXT.match(line)
        if setext and alone and above.strip() and not above.startswith((" ", "|", ">", "-", "#")):
            level = 1 if setext[1][0] == "=" else 2
            title_start = start - len(above) - 1
            found.append(Heading(_strip_inline(above.strip()), level, title_start, position))
    return found


def parse_markdown(text: str, uri: str, title: str | None = None) -> ParsedDocument:
    front = _FRONT_MATTER.match(text)
    if front:
        named = _FRONT_TITLE.search(front[1])
        title = named[1].strip("\"'") if named else title
        others = _FRONT_TITLE.sub("", front[1]).strip()
        text = f"{others}\n\n{text[front.end() :]}" if others else text[front.end() :]
    headings = _find_headings(text)
    title = title or (headings[0].title if headings else name_from(uri))
    sections = build_sections(text, title, headings, lambda _: uri)
    return ParsedDocument(title=title, text=text, sections=sections)


class MarkdownParser:
    media_types = frozenset({MediaType.MARKDOWN})

    def parse(self, document: RawDocument) -> ParsedDocument:
        return parse_markdown(decode(document.data), document.uri)
