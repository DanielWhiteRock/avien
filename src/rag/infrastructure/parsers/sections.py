"""Headings to nested sections, shared by every format that has headings."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath

from rag.domain.types import Section


@dataclass(frozen=True)
class Heading:
    title: str
    level: int
    """Any number that grows with depth; gaps are fine."""
    start: int
    body: int
    """Offsets of the heading's first character and of the text after it."""


def name_from(uri: str) -> str:
    """A readable title for a document that has none."""
    return PurePosixPath(uri).stem.replace("-", " ").replace("_", " ").strip() or uri


def build_sections(
    text: str, title: str, headings: Sequence[Heading], origin_at: Callable[[int], str]
) -> tuple[Section, ...]:
    """One section per heading, plus one for text before the first heading.

    Every path starts with the title, so a section is never separated from its page.
    """
    sections: list[Section] = []

    def add(path: tuple[str, ...], start: int, end: int) -> None:
        body = text[start:end]
        first = start + len(body) - len(body.lstrip())
        origin = origin_at(min(first, max(start, end - 1)))
        sections.append(
            Section(heading_path=path, char_start=start, char_end=end, origin_path=origin)
        )

    before = headings[0].start if headings else len(text)
    if text[:before].strip():
        add((title,), 0, before)
    open_headings: list[Heading] = []
    for index, heading in enumerate(headings):
        open_headings = [h for h in open_headings if h.level < heading.level] + [heading]
        path = tuple(h.title for h in open_headings)
        if path[0] != title:
            path = (title, *path)
        end = headings[index + 1].start if index + 1 < len(headings) else len(text)
        add(path, heading.body, end)
    return tuple(sections)
