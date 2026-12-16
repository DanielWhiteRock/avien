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


@pytest.mark.parametrize(
    "heading",
    [
        '19.3.&nbsp;Settings<a href="#x">#</a>',
        '19.3. Settings<a href="#x" title="Link">​</a>',
        '19.3. Settings <a class="headerlink" href="#x">¶</a>',
    ],
)
def test_anchor_links_are_not_part_of_a_heading(heading: str) -> None:
    doc = parse(f"<h1>T</h1><h2>{heading}</h2><p>x</p>")
    assert doc.sections[-1].heading_path == ("T", "19.3. Settings")


def test_links_in_headings_keep_their_text() -> None:
    assert parse('<h1><a href="/k">Kafka</a> guide</h1><p>x</p>').title == "Kafka guide"


@pytest.mark.parametrize("role", ["navigation", "search", "banner", "contentinfo"])
def test_furniture_marked_by_its_role_is_left_out(role: str) -> None:
    doc = parse(f'<body><div role="{role}"><h3>Menu</h3></div><h1>T</h1><p>Body</p></body>')
    assert (doc.title, doc.text) == ("T", "# T\n\nBody\n")


def test_main_content_can_be_marked_by_its_role() -> None:
    doc = parse('<body><div>Cookies</div><div role="main"><h1>T</h1><p>Body</p></div></body>')
    assert doc.text == "# T\n\nBody\n"


def test_anchor_links_are_removed_outside_headings_too() -> None:
    assert parse('<h1>T</h1><p>open()<a href="#open">¶</a> opens</p>').text.endswith(
        "open() opens\n"
    )


def test_every_article_is_kept_when_there_are_several() -> None:
    doc = parse("<body><article><h2>A</h2>one</article><article><h2>B</h2>two</article></body>")
    assert "one" in doc.text
    assert "two" in doc.text


def test_asides_and_section_headers_inside_the_content_are_kept() -> None:
    doc = parse(
        "<main><h1>Pump</h1><aside class='warning'>Never exceed 3.5 bar</aside>"
        "<section><header><h2>Draining</h2></header><p>Open valve B</p></section></main>"
    )
    assert "Never exceed 3.5 bar" in doc.text
    assert doc.sections[-1].heading_path == ("Pump", "Draining")


def test_page_wrapped_in_a_form_is_read_but_a_search_form_is_not() -> None:
    doc = parse(
        "<body><form id='aspnet'><h1>T</h1><p>Body</p><form><input><label>Find</label></form>"
        "</form></body>"
    )
    assert "Body" in doc.text
    assert "Find" not in parse("<body><h1>T</h1><p>x</p><form><label>Find</label></form>").text


def test_encoding_named_in_the_page_is_used() -> None:
    page = '<head><meta charset="windows-1255"></head><body><h1>שלום</h1><p>שעות</p></body>'
    data = page.encode("cp1255")
    document = raw("", MediaType.HTML).model_copy(update={"data": data})
    assert "שעות" in HtmlParser().parse(document).text


def test_very_deep_page_keeps_its_text() -> None:
    assert "deep" in parse("<body>" + "<div>" * 3000 + "deep" + "</div>" * 3000).text
