from rag.domain.coverage import uncovered_chars
from rag.domain.types import MediaType
from tests.unit.domain.test_chunk_rules import CHUNKER, document


def test_coverage_reports_a_dropped_table() -> None:
    table = "| a | b |\n| 1 | 2 |"
    doc = document(("One", "text"), ("Table", table))
    chunks = CHUNKER.chunk(doc, MediaType.MARKDOWN, "p.md")
    assert uncovered_chars(doc, chunks) == 0
    assert uncovered_chars(doc, chunks[:1]) == len("".join(table.split()))


def test_coverage_reports_text_that_no_section_holds() -> None:
    doc = document(("One", "text"))
    lost = doc.model_copy(update={"text": doc.text + "lost\nwords"})
    chunks = CHUNKER.chunk(doc, MediaType.MARKDOWN, "p.md")
    assert uncovered_chars(lost, chunks) == len("lostwords")


def test_headings_and_their_underlines_are_not_lost_text() -> None:
    doc = document(("=====\nOne\n=====", "text"))
    assert uncovered_chars(doc, CHUNKER.chunk(doc, MediaType.RST, "p.rst")) == 0
