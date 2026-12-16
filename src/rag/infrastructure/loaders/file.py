"""Files and folders the container can see: the docs and the inbox, nothing else."""

import posixpath
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import quote

from rag.domain.errors import (
    DocumentTooLarge,
    NoTextFound,
    TargetNotAllowed,
    TargetNotVisible,
    UnsupportedMedia,
)
from rag.domain.ingest_types import IngestTarget
from rag.domain.types import RawDocument, SourceKind
from rag.infrastructure.loaders.batch import Batch
from rag.infrastructure.loaders.media import SUFFIXES, SUPPORTED, from_name
from rag.infrastructure.parsers.decode import decode


@dataclass(frozen=True)
class Root:
    """A folder the server may read, and how its files are named in the index."""

    prefix: str
    path: Path
    collection: str | None = None
    """Fixed collection; without one, the request chooses."""
    suffixes: frozenset[str] = frozenset(SUFFIXES)


def public_url(docs: Path, uri: str) -> str | None:
    """The file on GitHub, at the commit that was indexed. Aiven's site shows newer docs."""
    head = docs / ".git/HEAD"
    commit = head.read_text().strip() if head.is_file() else ""
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        return None
    return f"https://github.com/aiven/devportal/blob/{commit}/{quote(uri)}"


def _as_on_disk(folder: Path, relative: str) -> str:
    """The name as the disk spells it, so that `Notes.md` and `notes.md` are one source."""

    def same(name: str) -> str:
        return unicodedata.normalize("NFC", name).casefold()

    parts: list[str] = []
    for part in PurePosixPath(relative).parts:
        here = folder.joinpath(*parts)
        names = sorted(one.name for one in here.iterdir()) if here.is_dir() else []
        alike = [name for name in names if same(name) == same(part)]
        parts.append(part if part in names or not alike else alike[0])
    return "/".join(parts) or "."


class FileLoader:
    def __init__(self, docs: Root, inbox: Root, host_inbox: str, max_bytes: int) -> None:
        self._docs = docs
        self._inbox = inbox
        self._host_inbox = host_inbox.rstrip("/")
        self._max_bytes = max_bytes

    def supports(self, target: IngestTarget) -> bool:
        return target.path is not None

    def open(self, target: IngestTarget) -> Batch:
        root, relative = self._locate(target.path or "")
        relative = _as_on_disk(root.path, relative)
        folder = None
        path = self._inside(root, relative)
        if path.is_dir():
            uris = self._list(root, path)
            if not uris:
                raise NoTextFound(f"No documents in {root.prefix}{relative}. {SUPPORTED}")
            if root is self._inbox:
                folder = root.prefix if relative == "." else f"{root.prefix}{relative}/"
        else:
            uris = (root.prefix + relative,)
        return Batch(uris, lambda uri: self._load(uri, target.collection), folder)

    def read_text(self, uri: str) -> str | None:
        """Another file of the same collection, for pages that include it."""
        root = self._root_of(uri)
        try:
            path = self._inside(root, uri.removeprefix(root.prefix))
            if not path.is_file() or path.stat().st_size > self._max_bytes:
                return None
            return decode(path.read_bytes())
        except (TargetNotAllowed, TargetNotVisible, OSError):
            return None

    def _root_of(self, uri: str) -> Root:
        return self._inbox if uri.startswith(self._inbox.prefix) else self._docs

    def _locate(self, given: str) -> tuple[Root, str]:
        """Accept the name a person would use: a host path, a container path or a short one."""
        path = given.strip().replace("\\", "/")
        starts = (
            (self._host_inbox, self._inbox),
            (str(self._inbox.path), self._inbox),
            (str(self._docs.path), self._docs),
            (self._inbox.prefix.rstrip("/"), self._inbox),
        )
        for start, root in starts:
            if path.rstrip("/") == start:
                return root, "."
            if path.startswith(start + "/"):
                return root, self._normal(path[len(start) :].lstrip("/"), given)
        if not path.startswith(("/", "~")) and ":" not in path:
            relative = self._normal(path, given)
            if (self._inbox.path / _as_on_disk(self._inbox.path, relative)).exists():
                return self._inbox, relative
            # A page of the docs needs its full path: "README.md" means the user's own.
            if "/" in relative and (self._docs.path / relative).is_file():
                return self._docs, relative
        name = PurePosixPath(path).name
        raise TargetNotVisible(
            f"{given} was not found. The server runs in a container and only sees files in "
            f"{self._host_inbox}. Copy the file into that folder, then call ingest with "
            f'path "{self._inbox.prefix}{name}".'
        )

    def _normal(self, relative: str, given: str) -> str:
        normal = posixpath.normpath(relative or ".")
        if normal == ".." or normal.startswith("../"):
            raise TargetNotAllowed(f"{given} leaves the folder the server may read.")
        return normal

    def _inside(self, root: Root, relative: str) -> Path:
        path = root.path / relative
        if not path.resolve().is_relative_to(root.path.resolve()):
            raise TargetNotAllowed(
                f"{root.prefix}{relative} points outside the folder the server may read. "
                f"Copy the file itself into {self._host_inbox}."
            )
        if not path.exists():
            raise TargetNotVisible(
                f"There is no file {root.prefix}{relative}. Copy it into {self._host_inbox} first."
            )
        return path

    def _list(self, root: Root, folder: Path) -> tuple[str, ...]:
        found = []
        for path in folder.rglob("*"):
            relative = path.relative_to(root.path)
            if path.suffix.lower() not in root.suffixes or not path.is_file():
                continue
            # `.github` holds documents; every other hidden folder holds tools' own files.
            hidden = [part for part in relative.parts if part.startswith(".")]
            if hidden and not (root is self._docs and hidden == [".github"]):
                continue
            found.append(root.prefix + relative.as_posix())
        return tuple(sorted(found))

    def _load(self, uri: str, collection: str) -> RawDocument:
        root = self._root_of(uri)
        path = self._inside(root, uri.removeprefix(root.prefix))
        media_type = from_name(uri)
        if media_type is None:
            raise UnsupportedMedia(f"{uri} cannot be read. {SUPPORTED}")
        size = path.stat().st_size
        if size > self._max_bytes:
            raise DocumentTooLarge(
                f"{uri} has {size:,} bytes; the limit is {self._max_bytes:,}. Split it first."
            )
        return RawDocument(
            uri=uri,
            kind=SourceKind.FILE,
            media_type=media_type,
            data=path.read_bytes(),
            collection=root.collection or collection,
            public_url=public_url(root.path, uri) if root is self._docs else None,
        )
