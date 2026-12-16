from collections.abc import Callable
from pathlib import Path

from rag.infrastructure.parsers.rst_resolver import ResolvedText, resolve

FIXTURES = Path(__file__).parents[2] / "fixtures" / "rst"
MYSQL = "docs/products/mysql/concepts/max-number-of-connections.rst"
Reader = Callable[[str], str | None]


def corpus(uri: str) -> str | None:
    path = FIXTURES / uri
    return path.read_text() if path.is_file() else None


def files(**pages: str) -> Reader:
    return lambda uri: pages.get(uri.removesuffix(".rst").replace("/", "_"))


def resolved(text: str, read: Reader = lambda _: None) -> ResolvedText:
    return resolve("page.rst", text, read)


def test_variable_defined_in_a_later_include_is_resolved() -> None:
    result = resolve(MYSQL, corpus(MYSQL) or "", corpus)
    assert "the number of allowed connections is 75 per GiB" in result.text
    assert "the number of allowed connections is 100 per GiB" in result.text
    assert "|mysql_" not in result.text
    assert "replace::" not in result.text
    assert result.included == {"includes/platform-variables.rst"}


def test_variable_defined_on_the_same_page() -> None:
    uri = "docs/products/postgresql/reference/list-of-extensions.rst"
    text = resolve(uri, corpus(uri) or "", corpus).text
    assert "Type for vector similarity search.  PG13 and newer" in text


def test_variable_from_the_site_configuration() -> None:
    text = resolve("docs/x.rst", "The |preview| tag. |icon-postgres| PostgreSQL", corpus).text
    assert text == "The preview tag.  PostgreSQL"


def test_variable_inside_a_variable() -> None:
    text = resolved(".. |a| replace:: 60 |unit|\n.. |unit| replace:: seconds\n\nAfter |a|.").text
    assert text.strip() == "After 60 seconds."


def test_variable_that_contains_itself_does_not_hang() -> None:
    assert "x" in resolved(".. |a| replace:: x |a|\n\n|a|").text


def test_pipes_that_are_not_variables_are_kept() -> None:
    table = "    |film_id|title |length|"
    assert resolved(table).text == table


def test_include_text_comes_from_the_included_file() -> None:
    result = resolved("Before\n\n.. include:: /inc.rst\n\nAfter", files(inc="Middle"))
    spans = {result.text[o.char_start : o.char_end].strip(): o.path for o in result.origins}
    assert spans == {"Before": "page.rst", "Middle": "inc.rst", "After": "page.rst"}


def test_include_relative_to_the_page() -> None:
    result = resolve("a/b/page.rst", ".. include:: ../inc.rst", files(a_inc="Found"))
    assert result.text.strip() == "Found"


def test_nested_includes_are_all_reported() -> None:
    read = files(one=".. include:: /two.rst", two="Deep")
    result = resolved(".. include:: /one.rst", read)
    assert result.text.strip() == "Deep"
    assert result.included == {"one.rst", "two.rst"}


def test_missing_include_warns_and_continues() -> None:
    result = resolved("Before\n\n.. include:: /gone.rst\n\nAfter")
    assert "Before" in result.text
    assert "After" in result.text
    assert result.warnings == ("page.rst: include not found: gone.rst",)


def test_include_cannot_leave_the_repository() -> None:
    asked: list[str] = []
    resolve("page.rst", ".. include:: ../../etc/passwd", lambda uri: asked.append(uri))
    assert asked == ["conf.py"]


def test_include_cycle_stops_with_a_warning() -> None:
    read = files(one="One\n\n.. include:: /two.rst", two="Two\n\n.. include:: /one.rst")
    result = resolved(".. include:: /one.rst", read)
    assert result.text.count("One") == 1
    assert result.warnings == ("two.rst: include cycle: one.rst",)


def test_literalinclude_is_shown_as_an_indented_block_without_its_options() -> None:
    page = "Run:\n\n.. literalinclude:: /code/a.py\n   :language: python\n\nDone"
    text = resolve(
        "page.rst", page, lambda uri: "Title\n=====\nprint(1)" if uri == "code/a.py" else None
    ).text
    assert "    Title\n    =====\n    print(1)" in text
    assert ":language:" not in text
    assert "Done" in text


def test_indented_include_keeps_its_indentation() -> None:
    text = resolved("- item\n\n  .. include:: /inc.rst", files(inc="a\nb")).text
    assert "  a\n  b" in text


def test_comments_and_link_targets_are_dropped() -> None:
    text = resolved("..\n  hidden note\n\n.. also hidden\n\n.. _label:\n\nShown").text
    assert text.strip() == "Shown"


def test_directives_and_footnotes_are_not_comments() -> None:
    source = ".. note::\n\n   Read this.\n\n.. [1] A footnote"
    assert resolved(source).text == source


def test_origins_cover_the_whole_text_in_order() -> None:
    result = resolve(MYSQL, corpus(MYSQL) or "", corpus)
    ends = [0] + [origin.char_end for origin in result.origins]
    assert [origin.char_start for origin in result.origins] == ends[:-1]
    assert ends[-1] == len(result.text)
