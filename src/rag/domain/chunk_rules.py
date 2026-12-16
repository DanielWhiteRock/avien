"""One section, one chunk; only sections that are too long for the model are split."""

import hashlib
import re
from collections.abc import Callable, Iterator
from pathlib import PurePosixPath

from rag.domain.identifiers import extract_identifiers
from rag.domain.ports.ingestion import TokenCounter
from rag.domain.types import Chunk, MediaType, ParsedDocument, Section

type Cleaner = Callable[[str, MediaType], str]
type Span = tuple[int, int]

_ITEM = r"[ \t]*(?:[-*•]|\d+[.)])[ \t]"
_PIECES = (
    # From the largest natural unit to the smallest; each is tried only when the one before
    # it is still too long.
    re.compile(r"(?:^[ \t]+\S.*\n?(?:[ \t]*\n)*)+|(?:^\S.*\n?)+(?:[ \t]*\n)*", re.MULTILINE),
    re.compile(r"(?:^.*\S.*\n?)+(?:[ \t]*\n)*", re.MULTILINE),
    re.compile(rf"^{_ITEM}.*\n?(?:(?!{_ITEM}).*\n?)*|^.*\n?", re.MULTILINE),
    re.compile(r"^.*\n?", re.MULTILINE),
    re.compile(r"\s*\S+\s*"),
)  # fmt: skip
_BREAK = re.compile(r"\n|(?<=[.!?]) ")
_GENERIC_FOLDERS = frozenset({
    "docs", "doc", "products", "howto", "how-to", "reference", "concepts", "includes",
    "inbox", "src", "content", "pages", "tools", "platform", "get-started", "integrations",
    "code", "community", ".github",
})  # fmt: skip
_CHARS_PER_TOKEN = 10
_MAX_PREFIX_SHARE = 3
_TITLE_AND_HEADING = 2


def embed_sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _folder_hint(uri: str, heading_path: tuple[str, ...]) -> tuple[str, ...]:
    """Folder names that say what a page is about, when its headings do not."""
    if "://" in uri:
        return ()
    known = " ".join(heading_path).lower()
    return tuple(
        name
        for name in PurePosixPath(uri).parts[:-1]
        if name not in _GENERIC_FOLDERS and name.replace("-", " ").lower() not in known
    )


def _trim(text: str, start: int, end: int) -> Span:
    body = text[start:end]
    # Keep the indentation of the first line: in code it has a meaning.
    lead = len(body) - len(body.lstrip())
    line_start = body.rfind("\n", 0, lead) + 1
    return start + line_start, start + len(body.rstrip())


def _headings_without_text(document: ParsedDocument) -> dict[int, Span]:
    """Where the headings are that say something themselves: "## Alice: extension 4471".

    Not those with other headings below them, whose chunks carry them, and not a lone title.
    """
    found: dict[int, Span] = {}
    sections = document.sections
    for number, section in enumerate(sections):
        path = section.heading_path
        below = sections[number + 1].heading_path if number + 1 < len(sections) else ()
        parent = len(below) > len(path) and below[: len(path)] == path
        body = document.text[section.char_start : section.char_end]
        if body.strip() or parent or len(path) < _TITLE_AND_HEADING:
            continue
        previous = sections[number - 1].char_end if number else 0
        found[number] = (previous, section.char_start)
    return found


class SectionChunker:
    version = 3

    def __init__(
        self,
        counter: TokenCounter,
        clean: Cleaner,
        max_tokens: int = 450,
        overlap_tokens: int = 50,
    ) -> None:
        self._counter = counter
        self._clean = clean
        self._max_tokens = max_tokens
        self._max_chars = max_tokens * _CHARS_PER_TOKEN
        self._overlap = overlap_tokens

    def chunk(self, document: ParsedDocument, media_type: MediaType, uri: str) -> tuple[Chunk, ...]:
        chunks: list[Chunk] = []
        headings = _headings_without_text(document)
        for number, section in enumerate(document.sections):
            prefix = self._prefix(uri, section.heading_path)

            def build(span: Span, section: Section = section, prefix: str = prefix) -> Chunk:
                content = document.text[span[0] : span[1]]
                embed_text = prefix + self._clean(content, media_type).strip()
                return Chunk(
                    ordinal=len(chunks),
                    heading_path=section.heading_path,
                    origin_path=section.origin_path,
                    char_start=span[0],
                    char_end=span[1],
                    content=content,
                    embed_text=embed_text,
                    token_count=self._counter.count(embed_text),
                    identifiers=extract_identifiers(embed_text),
                )

            start, end = _trim(document.text, section.char_start, section.char_end)
            if number in headings:
                start, end = _trim(document.text, *headings[number])
            if not document.text[start:end].strip():
                continue
            for chunk in self._split(document.text, (start, end), build):
                chunks.append(chunk)
        return tuple(chunks)

    def _prefix(self, uri: str, heading_path: tuple[str, ...]) -> str:
        words = " > ".join((*_folder_hint(uri, heading_path), *heading_path)).split()
        budget = self._max_tokens // _MAX_PREFIX_SHARE
        while len(words) > 1 and self._counter.count(" ".join(words)) > budget:
            words = words[: len(words) * 3 // 4]
        return " ".join(words) + "\n\n"

    def _fits(self, chunk: Chunk) -> bool:
        return chunk.token_count <= self._max_tokens and len(chunk.content) <= self._max_chars

    def _split(self, text: str, span: Span, build: Callable[[Span], Chunk]) -> Iterator[Chunk]:
        whole = build(span)
        if self._fits(whole):
            yield whole
            return
        pieces = self._pieces(text, span, build, 0)
        index = 0
        while index < len(pieces):
            own_start = pieces[index][0]
            start = self._overlap_start(text, own_start, span[0]) if index else own_start
            last, best = self._longest(pieces, index, start, build)
            if best is None:
                last, best = self._longest(pieces, index, own_start, build)
            if best is None:  # cannot happen: every piece fits on its own
                raise AssertionError("a piece is longer than a chunk")
            yield build(_trim(text, best.char_start, best.char_end))
            index = last + 1

    def _longest(
        self, pieces: list[Span], first: int, start: int, build: Callable[[Span], Chunk]
    ) -> tuple[int, Chunk | None]:
        """The most pieces, from `first` on, that fit in one chunk."""
        best: tuple[int, Chunk | None] = (first, None)
        low, high = first, first
        while high < len(pieces):  # grow in doubling steps, then search between
            candidate = build((start, pieces[high][1]))
            if not self._fits(candidate):
                break
            best = (high, candidate)
            low, high = high + 1, high + (high - first) + 1
        high = min(high, len(pieces)) - 1
        while low <= high:
            middle = (low + high) // 2
            candidate = build((start, pieces[middle][1]))
            if self._fits(candidate):
                best = (middle, candidate)
                low = middle + 1
            else:
                high = middle - 1
        return best

    def _pieces(
        self, text: str, span: Span, build: Callable[[Span], Chunk], level: int
    ) -> list[Span]:
        """Cut into natural units, going finer only where a unit is too long."""
        if level == len(_PIECES):
            step = self._max_tokens // 2
            return [(at, min(at + step, span[1])) for at in range(*span, step)]
        pieces: list[Span] = []
        position = span[0]
        for match in _PIECES[level].finditer(text, *span):
            if match.end() == match.start():
                continue
            piece = (position, match.end())
            position = match.end()
            if self._fits(build(piece)):
                pieces.append(piece)
            else:
                pieces.extend(self._pieces(text, piece, build, level + 1))
        if position < span[1]:
            pieces.extend(self._pieces(text, (position, span[1]), build, level + 1))
        return pieces

    def _overlap_start(self, text: str, position: int, floor: int) -> int:
        """Step back over whole lines, or sentences, for at most the overlap."""
        # Text further back than this cannot fit in the overlap, so do not look at it.
        floor = max(floor, position - self._overlap * _CHARS_PER_TOKEN)
        for match in _BREAK.finditer(text, floor, position):
            start = match.end()
            if start < position and self._counter.count(text[start:position]) <= self._overlap:
                return start
        return position
