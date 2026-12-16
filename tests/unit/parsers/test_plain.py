from rag.domain.types import MediaType
from rag.infrastructure.parsers.plain import PlainTextParser
from tests.unit.parsers.helpers import outline, raw


def test_text_is_one_section_named_after_the_file() -> None:
    doc = PlainTextParser().parse(
        raw("# not a heading\ntext", MediaType.TEXT, "inbox/my_notes.txt")
    )
    assert outline(doc) == [(("my notes",), "# not a heading\ntext")]


def test_blank_file_has_no_sections() -> None:
    assert PlainTextParser().parse(raw(" \n", MediaType.TEXT)).sections == ()
