import re
from collections.abc import Sequence
from itertools import pairwise

from hypothesis import given, settings
from hypothesis import strategies as st

from rag.domain.chunk_rules import SectionChunker, embed_sha256
from rag.domain.coverage import uncovered_chars
from rag.domain.types import Chunk, MediaType, ParsedDocument
from rag.infrastructure.parsers.sections import Heading, build_sections


class Words:
    """Counts words and signs, roughly like the real tokenizer."""

    def count(self, text: str) -> int:
        return len(re.findall(r"\w+|[^\w\s]", text))


CHUNKER = SectionChunker(Words(), lambda text, _: text)


def document(*parts: tuple[str, str], title: str = "Title") -> ParsedDocument:
    """Sections one level below the title, given as (heading, body)."""
    text = ""
    headings: list[Heading] = []
    for heading, body in parts:
        start = len(text)
        if heading:
            text += f"{heading}\n"
            headings.append(Heading(heading, 1, start, len(text)))
        text += f"{body}\n\n"
    return ParsedDocument(
        title=title, text=text, sections=build_sections(text, title, headings, lambda _: "p.rst")
    )


def chunk(doc: ParsedDocument, uri: str = "p.rst") -> Sequence[Chunk]:
    return CHUNKER.chunk(doc, MediaType.RST, uri)


def check_promises(doc: ParsedDocument, chunks: Sequence[Chunk]) -> None:
    assert [c.ordinal for c in chunks] == list(range(len(chunks)))
    assert all(doc.text[c.char_start : c.char_end] == c.content for c in chunks)
    assert all(c.token_count <= 450 for c in chunks)
    assert all(c.token_count == Words().count(c.embed_text) for c in chunks)
    assert all(len(c.content) <= 4500 for c in chunks)
    assert uncovered_chars(doc, chunks) == 0


BODY = st.text(alphabet="ab_.-*|` \n\t", max_size=1500) | st.lists(
    st.sampled_from(["word " * 60, "- item", "", "    code", "```", "x" * 6000, "| a | b |"]),
    max_size=25,
).map("\n".join)


@settings(max_examples=150, deadline=None)
@given(st.lists(st.tuples(st.sampled_from(["", "One", "Two " * 300]), BODY), max_size=5))
def test_offsets_cap_and_coverage(parts: list[tuple[str, str]]) -> None:
    doc = document(*parts)
    check_promises(doc, chunk(doc))


def test_one_paragraph_of_100_000_characters() -> None:
    doc = document(("", "lorem ipsum " * 8334))
    chunks = chunk(doc)
    assert len(chunks) > 30
    check_promises(doc, chunks)


def test_text_without_spaces_is_still_split() -> None:
    doc = document(("", "x" * 20_000))
    chunks = chunk(doc)
    assert len(chunks) == 5
    check_promises(doc, chunks)


def test_document_without_headings_uses_its_title() -> None:
    (only,) = chunk(document(("", "Some text."), title="My notes"))
    assert only.heading_path == ("My notes",)
    assert only.embed_text == "My notes\n\nSome text."


def test_heading_without_text_makes_no_chunk() -> None:
    assert [c.heading_path[-1] for c in chunk(document(("Empty", ""), ("Full", "x")))] == ["Full"]


def test_small_sections_are_not_merged() -> None:
    doc = document(("ip_filter", "Allow incoming."), ("service_log", "Store logs."))
    assert [c.heading_path[-1] for c in chunk(doc)] == ["ip_filter", "service_log"]


def test_neighbours_overlap_a_little() -> None:
    lines = "\n".join(f"line {number} has some words in it" for number in range(200))
    chunks = chunk(document(("", lines)))
    for first, second in pairwise(chunks):
        shared = lines[second.char_start : first.char_end]
        assert 0 < Words().count(shared) <= 50
        assert shared.startswith("line ")


def test_code_block_that_fits_is_kept_whole() -> None:
    prose = "word " * 300
    code = "\n".join(f"    step_{number} = {number}" for number in range(40))
    code = code[:200] + "\n\n" + code[201:]
    chunks = chunk(document(("", f"{prose}\n\n{code}")))
    assert any(code.strip() in c.content for c in chunks)


def test_long_code_block_is_split_between_lines() -> None:
    lines = [f"    value_{number} = compute({number}, 'x')" for number in range(200)]
    chunks = chunk(document(("", "\n".join(lines))))
    assert len(chunks) > 1
    wanted = {line.strip() for line in lines}
    assert all(line.strip() in wanted for c in chunks for line in c.content.splitlines())


def test_embed_text_starts_with_the_heading_path() -> None:
    title = "Advanced parameters for Aiven for Apache Kafka®"
    (only,) = chunk(
        document(("ip_filter", "Allow."), title=title),
        "docs/products/kafka/reference/advanced-params.rst",
    )
    assert only.embed_text == f"{title} > ip_filter\n\nAllow."
    assert only.identifiers == {"ip_filter"}


def test_folder_names_the_product_when_the_title_does_not() -> None:
    (only,) = chunk(
        document(("ip_filter", "Allow."), title="List of advanced parameters"),
        "docs/products/clickhouse/reference/advanced-params.rst",
    )
    assert only.embed_text.startswith("clickhouse > List of advanced parameters > ip_filter\n\n")
    assert only.heading_path == ("List of advanced parameters", "ip_filter")


def test_markup_is_cleaned_for_the_model_but_kept_for_the_reader() -> None:
    chunker = SectionChunker(Words(), lambda text, _: text.replace("*", ""))
    (only,) = chunker.chunk(document(("", "**bold**")), MediaType.RST, "p.rst")
    assert only.content == "**bold**"
    assert only.embed_text == "Title\n\nbold"


def test_hash_changes_with_the_text() -> None:
    assert embed_sha256("a") == embed_sha256("a") != embed_sha256("b")


def test_heading_that_is_the_whole_fact_becomes_a_chunk() -> None:
    doc = document(
        ("Call in order", "Start here"), ("Alice: extension 4471", ""), ("Bob: 4472", "")
    )
    chunks = chunk(doc)
    check_promises(doc, chunks)
    assert [c.content for c in chunks] == ["Start here", "Alice: extension 4471", "Bob: 4472"]


def test_heading_over_other_headings_or_alone_is_no_chunk() -> None:
    text = "Guide\nSetup\nRun it\n"
    headings = [Heading("Guide", 1, 0, 6), Heading("Setup", 2, 6, 12)]
    doc = ParsedDocument(
        title="Guide", text=text, sections=build_sections(text, "Guide", headings, lambda _: "p")
    )
    assert [c.content for c in chunk(doc)] == ["Run it"]
    assert chunk(document(("Only a title", ""), title="Only a title")) == ()
