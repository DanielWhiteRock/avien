from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from rag.domain.types import MediaType, ParsedDocument, RawDocument, Section, SourceKind
from rag.infrastructure.parsers.rst import RstParser, strip_markup

FIXTURES = Path(__file__).parents[2] / "fixtures" / "rst"
KAFKA = "docs/products/kafka/reference/advanced-params.rst"
KAFKA_TITLE = "Advanced parameters for Aiven for Apache Kafka®"


def corpus(uri: str) -> str | None:
    path = FIXTURES / uri
    return path.read_text() if path.is_file() else None


def parse(text: str, uri: str = "docs/my-page.rst") -> ParsedDocument:
    raw = RawDocument(
        uri=uri, kind=SourceKind.FILE, media_type=MediaType.RST,
        data=text.encode(), collection="c",
    )  # fmt: skip
    return RstParser(corpus).parse(raw)


def paths(doc: ParsedDocument) -> list[tuple[str, ...]]:
    return [section.heading_path for section in doc.sections]


def body(doc: ParsedDocument, section: Section) -> str:
    return doc.text[section.char_start : section.char_end].strip()


def test_included_parameters_sit_under_the_product_title() -> None:
    doc = parse(corpus(KAFKA) or "", KAFKA)
    section = next(s for s in doc.sections if s.heading_path[-1] == "ip_filter")
    assert section.heading_path == (KAFKA_TITLE, "ip_filter")
    assert section.origin_path == "includes/config-kafka.rst"
    assert "Allow incoming connections from CIDR address block" in body(doc, section)
    assert doc.included == {"includes/config-kafka.rst"}


def test_nested_parameter_keeps_its_parent() -> None:
    assert (KAFKA_TITLE, "private_access", "kafka") in paths(parse(corpus(KAFKA) or "", KAFKA))


def test_heading_levels_follow_order_of_first_use() -> None:
    doc = parse("T\n~~~~\n\nA\n====\na\n\nB\n----\nb\n\nC\n====\nc")
    assert paths(doc) == [("T",), ("T", "A"), ("T", "A", "B"), ("T", "C")]
    assert [body(doc, section) for section in doc.sections] == ["", "a", "b", "c"]


def test_overlined_title_is_one_heading_and_its_own_level() -> None:
    doc = parse("====\nTop\n====\nintro\n\nNext\n====\ntext")
    assert paths(doc) == [("Top",), ("Top", "Next")]
    assert body(doc, doc.sections[0]) == "intro"


@pytest.mark.parametrize(
    "text",
    [
        "=====  =====\nName   Value\n=====  =====\na      b\n=====  =====",
        "::\n\n    # comment\n    ---------\n    code",
        "Paragraph\n\n----------\n\nAfter a line",
        "+----+\n| ab |\n+----+",
        "Not a long enough underline\n--\n",
    ],
)
def test_lines_that_only_look_like_headings(text: str) -> None:
    assert paths(parse(f"Title\n=====\n\n{text}")) == [("Title",)]


def test_text_before_the_title_belongs_to_the_page() -> None:
    doc = parse(":orphan:\n\nWelcome.\n\nTitle\n=====\ntext")
    assert doc.title == "Title"
    assert paths(doc) == [("Title",), ("Title",)]
    assert body(doc, doc.sections[0]) == "Welcome."


def test_page_without_headings_is_named_after_its_file() -> None:
    doc = parse("Only text.")
    assert doc.title == "my page"
    assert paths(doc) == [("my page",)]


def test_empty_file_has_no_sections() -> None:
    assert parse("\n\n").sections == ()


def test_heading_text_has_no_markup() -> None:
    assert parse("MySQL ``max_connections``\n=========================\nx").title == (
        "MySQL max_connections"
    )


@pytest.mark.parametrize(
    ("rst", "plain"),
    [
        (
            ":doc:`Prometheus metrics </docs/x>` and ``max_connections``",
            "Prometheus metrics and max_connections",
        ),
        ("See `the site <https://a.io>`__ or `here <https://b.io>`_.", "See the site or here."),
        ("**Plan** and *type* of 2 * 3 * 4", "Plan and type of 2 * 3 * 4"),
        (":ref:`backups`", "backups"),
        (":math:`{max\\_connections} =` 75 x 2", "max_connections = 75 x 2"),
        (".. note::\n\n   Be careful.", "note:\n\n   Be careful."),
        (".. code-block:: bash\n   :caption: Run\n\n   avn user", "\n   avn user"),
        (".. image:: /images/a.png\n   :alt: The plan page", "The plan page"),
        ("--plan and a_b_c stay", "--plan and a_b_c stay"),
    ],
)
def test_strip_markup(rst: str, plain: str) -> None:
    assert strip_markup(rst).strip("\n") == plain.strip("\n")


LINES = st.sampled_from(
    ["", "text", "Heading", "=======", "-------", "~~~~~~~", "    code", ".. note::", "|a|", "* x"]
)


@given(st.lists(LINES, max_size=30))
def test_sections_are_ordered_and_inside_the_text(lines: list[str]) -> None:
    doc = parse("\n".join(lines))
    previous = 0
    for section in doc.sections:
        assert previous <= section.char_start <= section.char_end <= len(doc.text)
        assert section.heading_path[0] == doc.title
        previous = section.char_end


@pytest.mark.parametrize("marker", [".. tableofcontents::", ".. contents::\n   :depth: 2"])
def test_a_list_that_only_the_website_fills_in_is_left_out(marker: str) -> None:
    doc = parse(f"Data migration\n==============\n\n{marker}\n\nAfter\n")
    assert doc.text.split() == ["Data", "migration", "==============", "After"]
