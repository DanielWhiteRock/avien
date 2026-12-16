from collections.abc import Callable
from dataclasses import dataclass

from rag.domain.types import RawDocument


@dataclass(frozen=True)
class Batch:
    """The documents behind one target, read one at a time."""

    uris: tuple[str, ...]
    read: Callable[[str], RawDocument]
    folder: str | None = None
    """What the names of all documents in a folder of the inbox start with."""

    def load(self, uri: str) -> RawDocument:
        return self.read(uri)
