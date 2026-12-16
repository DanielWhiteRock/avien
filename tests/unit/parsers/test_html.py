import pytest

from rag.domain.errors import NoTextFound
from rag.domain.types import MediaType, ParsedDocument
from rag.infrastructure.parsers.html import HtmlParser
from tests.unit.parsers.helpers import outline, raw


def parse(text: str) -> ParsedDocument:
    return HtmlParser().parse(raw(text, MediaType.HTML))


def test_headings_make_sections() -> None:
    doc = parse("<html><body><h1>T</h1><p>intro</p><h2>A</h2><p>a</p></body></html>")
    assert outline(doc) == [(("T",), "intro"), (("T", "A"), "a")]


def test_page_furniture_is_left_out() -> None:
    doc = parse(
        "<body><nav>Menu</nav><header>Logo</header><h1>T</h1><p>Keep</p><script>var x</script>"
        "<style>.a{}</style><aside>Ad</aside><footer>Legal</footer></body>"
    )
    assert "Keep" in doc.text
    for word in ("Menu", "Logo", "var x", ".a{}", "Ad", "Legal"):
        assert word not in doc.text


@pytest.mark.parametrize("tag", ["main", "article"])
def test_main_content_is_preferred(tag: str) -> None:
    doc = parse(f"<body><div>Cookie notice</div><{tag}><h1>T</h1><p>Body</p></{tag}></body>")
    assert "Body" in doc.text
    assert "Cookie" not in doc.text


def test_heading_inside_a_header_of_the_article_survives() -> None:
    doc = parse("<main><header><h1>Real title</h1></header><p>Body</p></main>")
    assert doc.title == "Real title"


def test_empty_main_falls_back_to_the_body() -> None:
    assert "Body" in parse("<body><main></main><p>Body</p></body>").text


def test_table_keeps_rows_and_columns() -> None:
    doc = parse(
        "<h1>T</h1><table><tr><th>Plan</th><th>RAM</th></tr>"
        "<tr><td>Startup-4</td><td>4 GB</td></tr></table>"
    )
    assert "| Startup-4 | 4 GB |" in doc.text


def test_code_block_keeps_its_lines() -> None:
    assert "a = 1\n# b\nc = 2" in parse("<h1>T</h1><pre>a = 1\n# b\nc = 2</pre>").text


def test_comment_in_a_code_block_is_not_a_heading() -> None:
    assert len(parse("<h1>T</h1><pre># b</pre>").sections) == 1


def test_title_tag_is_used_without_a_heading() -> None:
    assert parse("<html><head><title>From tag</title></head><body><p>x</p></body>").title == (
        "From tag"
    )


def test_page_that_needs_javascript_is_refused() -> None:
    with pytest.raises(NoTextFound, match="JavaScript"):
        parse("<body><div id='root'></div><script>app()</script></body>")
