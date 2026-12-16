from rag.domain.types import MediaType, ParsedDocument
from rag.infrastructure.parsers.markdown import MarkdownParser, strip_markdown
from tests.unit.parsers.helpers import outline, raw


def parse(text: str) -> ParsedDocument:
    return MarkdownParser().parse(raw(text, MediaType.MARKDOWN))


def test_headings_make_nested_sections() -> None:
    doc = parse("# T\nintro\n## A\na\n### B\nb\n## C\nc")
    assert outline(doc) == [
        (("T",), "intro"),
        (("T", "A"), "a"),
        (("T", "A", "B"), "b"),
        (("T", "C"), "c"),
    ]


def test_skipped_heading_level() -> None:
    assert outline(parse("# T\n### Deep\nx")) == [(("T",), ""), (("T", "Deep"), "x")]


def test_first_heading_below_level_one_is_still_the_title() -> None:
    doc = parse("## Setup\na\n## Use\nb")
    assert doc.title == "Setup"
    assert [path for path, _ in outline(doc)] == [("Setup",), ("Setup", "Use")]


def test_hash_inside_a_code_fence_is_not_a_heading() -> None:
    doc = parse("# T\n```bash\n# comment\n```\n~~~\n## also not\n~~~\nend")
    assert [path for path, _ in outline(doc)] == [("T",)]
    assert "# comment" in outline(doc)[0][1]


def test_shorter_fence_does_not_close_a_longer_one() -> None:
    doc = parse("# T\n````\n```\n# inside\n````\n## Real\nx")
    assert [path for path, _ in outline(doc)] == [("T",), ("T", "Real")]


def test_unclosed_fence_runs_to_the_end() -> None:
    assert len(parse("# T\n```\n# not a heading").sections) == 1


def test_setext_headings() -> None:
    doc = parse("Title\n=====\na\n\nPart\n----\nb")
    assert outline(doc) == [(("Title",), "a"), (("Title", "Part"), "b")]


def test_horizontal_rule_and_table_are_not_headings() -> None:
    doc = parse("# T\na\n\n---\n\n| x | y |\n|---|---|\n| 1 | 2 |\n")
    assert len(doc.sections) == 1


def test_front_matter_gives_the_title_and_is_not_text() -> None:
    doc = parse('---\ntitle: "My page"\ntags: [a]\n---\nHello\n## Part\nx')
    assert doc.title == "My page"
    assert outline(doc) == [(("My page",), "Hello"), (("My page", "Part"), "x")]


def test_heading_markup_and_closing_hashes_are_removed() -> None:
    assert parse("# The `rag` **tool** [docs](http://x) ##\nx").title == "The rag tool docs"


def test_hashtag_is_not_a_heading() -> None:
    assert parse("#hashtag").title == "my file"


def test_strip_markdown_keeps_words_and_code() -> None:
    source = "See **the** [guide](http://x/y) and `max_wal` ![plan](p.png)\n```sql\nSELECT *\n```"
    assert strip_markdown(source) == "See the guide and max_wal plan\nSELECT *"


def test_strip_markdown_keeps_snake_case_and_arithmetic() -> None:
    assert strip_markdown("auto_create_topics 2 * 3 * 4") == "auto_create_topics 2 * 3 * 4"
