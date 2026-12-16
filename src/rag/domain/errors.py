"""Errors whose message is written for the person, or the Claude, who has to act on it."""


class RagError(Exception):
    """Base of every expected failure."""


class TargetNotVisible(RagError):
    """The file exists for the user, but not inside the container."""


class TargetNotAllowed(RagError):
    """The target is outside what the server may read."""


class UnsupportedMedia(RagError):
    """The type cannot be read."""


class DocumentTooLarge(RagError):
    """Over the size limit."""


class NoTextFound(RagError):
    """Readable, but without text."""


class SourceNotReachable(RagError):
    """A URL that could not be fetched."""


class SourceNotFound(RagError):
    """No such source in the index."""


class DatabaseUnavailable(RagError):
    """Postgres cannot be reached."""


class ModelMismatch(RagError):
    """The index was built with another embedding model."""


class EngineFailed(RagError):
    """The program that answers or judges did not give a usable result."""
