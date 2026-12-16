"""Reduce RST markup to the words a reader sees."""

import re

_DIRECTIVE = re.compile(r"^(\s*)\.\.\s+([\w-]+)::[ \t]*(.*)$")
_OPTION = re.compile(r"^\s+:([\w-]+):[ \t]*(.*)$")
_ADMONITIONS = {
    "attention", "caution", "danger", "error", "hint", "important",
    "note", "seealso", "tip", "topic", "warning",
}  # fmt: skip
_TITLED = {"dropdown", "grid-item-card", "rubric", "tab-item", "admonition", "list-table"}
_MATH = re.compile(r":math:`([^`]+)`")
_ROLE_WITH_TARGET = re.compile(r":[\w:-]+:`([^`<]+?)\s*<[^`>]*>`")
_ROLE = re.compile(r":[\w:-]+:`([^`]+)`")
_LINK = re.compile(r"`([^`<]+?)\s*<[^`>]*>`_{1,2}")
_LITERAL = re.compile(r"``([^`]+)``")
_BOLD = re.compile(r"\*\*(\S(?:[^*\n]*?\S)?)\*\*")
_ITALIC = re.compile(r"(?<![\w*])\*(\S(?:[^*\n]*?\S)?)\*(?![\w*])")
_PLAIN_ROLE = re.compile(r"(?<![`\w])`([^`\n]+)`(?![`\w])")


def plain_math(latex: str) -> str:
    """Readable text for the simple formulas the docs use."""
    text = re.sub(r"\\frac\{([^{}]*)\}\{([^{}]*)\}", r"\1/\2", latex)
    text = text.replace("\\_", "_").replace("\\times", "×")
    text = re.sub(r"\\([a-zA-Z]+)", r"\1", text)
    return " ".join(text.replace("{", "").replace("}", "").split())


def strip_inline(text: str) -> str:
    text = _MATH.sub(lambda match: plain_math(match[1]), text)
    for pattern in (
        _ROLE_WITH_TARGET, _ROLE, _LINK, _LITERAL, _BOLD, _ITALIC, _PLAIN_ROLE,
    ):  # fmt: skip
        text = pattern.sub(r"\1", text)
    return text


def _directive_text(indent: str, name: str, argument: str) -> str | None:
    name = name.lower()
    if name in _ADMONITIONS:
        return f"{indent}{name}: {strip_inline(argument)}".rstrip()
    if name in _TITLED and argument:
        return indent + strip_inline(argument)
    return None


def strip_markup(rst: str) -> str:
    lines: list[str] = []
    in_options = False
    for line in rst.split("\n"):
        directive = _DIRECTIVE.match(line)
        if directive:
            in_options = True
            text = _directive_text(*directive.groups())
            if text is not None:
                lines.append(text)
            continue
        option = _OPTION.match(line) if in_options else None
        if option:
            if option[1] == "alt":
                lines.append(option[2])
            continue
        in_options = False
        lines.append(strip_inline(line))
    return "\n".join(lines)
