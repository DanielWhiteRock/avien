from collections.abc import Callable
from dataclasses import dataclass

from rag.domain.types import RawDocument


@dataclass(frozen=True)
class Batch:
    """The documents behind one target, read one at a time."""

    uris: tuple[str, ...]
    read: Callable[[str], RawDocument]

    def load(self, uri: str) -> RawDocument:
        return self.read(uri)
