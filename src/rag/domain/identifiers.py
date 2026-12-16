"""Exact names that meaning-based search blurs: settings, flags, errors and classes."""

import re

_FLAG = re.compile(r"(?<![\w-])--[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
_DOTTED = re.compile(r"(?<![\w./@-])[a-z][a-z0-9_]+(?:\.[a-z][a-z0-9_]+)+(?![\w/@(-])")
_SNAKE = re.compile(r"(?<![a-z0-9_])[a-z][a-z0-9]*(?:_[a-z0-9]+)+(?![a-z0-9_])")
# Three words or more: two would include product names such as OpenSearch.
_JOINED = re.compile(r"\b(?:[A-Z][a-z]+){3,}\b")
# Last parts of host names and file names.
_NOT_SETTINGS = frozenset({
    "com", "org", "net", "io", "dev", "app", "co", "html", "htm", "md", "rst", "txt", "py",
    "js", "ts", "go", "java", "php", "rb", "sh", "sql", "json", "yaml", "yml", "toml",
    "xml", "csv", "cfg", "conf", "ini", "env", "pem", "key", "cert", "crt", "jks", "p12",
    "zip", "gz", "tar", "jar", "png", "svg", "jpg", "gif", "pdf", "tf", "lock", "log",
})  # fmt: skip


def extract_identifiers(text: str) -> frozenset[str]:
    """Lower-case names found in the text, such as `max_connections` or `log.retention.ms`."""
    joined = {name.lower() for name in _JOINED.findall(text)}
    text = text.lower()
    dotted = {
        name for name in _DOTTED.findall(text) if name.rsplit(".", 1)[-1] not in _NOT_SETTINGS
    }
    return frozenset(dotted.union(joined, _FLAG.findall(text), _SNAKE.findall(text)))
