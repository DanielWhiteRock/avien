"""Web pages: the main content, as Markdown."""

from bs4 import BeautifulSoup, Tag
from bs4.dammit import EncodingDetector
from markdownify import ATX, MarkdownConverter

from rag.domain.errors import NoTextFound
from rag.domain.types import MediaType, ParsedDocument, RawDocument
from rag.infrastructure.parsers.decode import decode
from rag.infrastructure.parsers.markdown import parse_markdown

_FURNITURE = [
    "nav", "header", "footer", "aside", "script", "style", "noscript", "template",
    "svg", "form", "button", "iframe",
]  # fmt: skip
_HEADINGS = ["h1", "h2", "h3", "h4", "h5", "h6"]
_CONTENT = ["main", "article", "section"]
_FURNITURE_ROLES = ["navigation", "search", "banner", "contentinfo", "complementary"]
_ANCHOR_SIGNS = "#¶§🔗\u200b \n"


def _main_content(soup: BeautifulSoup) -> Tag:
    articles = soup.find_all("article")
    # Several articles are a list of posts or parts: choosing one would lose the others.
    only = articles[0] if len(articles) == 1 else None
    for found in (soup.find("main"), soup.find(role="main"), only):
        if isinstance(found, Tag) and found.get_text(strip=True):
            return found
    return soup.body or soup


def _is_content(tag: Tag) -> bool:
    """The same elements hold a site's menus and a page's own titles and warnings."""
    inside = tag.find_parent(_CONTENT) is not None or tag.find_parent(role="main") is not None
    if tag.name == "header":
        return tag.find(_HEADINGS if inside else "h1") is not None
    if tag.name == "aside":
        return inside
    # Some systems wrap the whole page in a form.
    return tag.name == "form" and tag.find([*_HEADINGS, "p", "table"]) is not None


def _remove_furniture(root: Tag) -> None:
    for tag in root.find_all(_FURNITURE):
        if not _is_content(tag):
            tag.extract()
    for tag in root.find_all(role=_FURNITURE_ROLES):
        tag.extract()


def _remove_anchor_signs(root: Tag) -> None:
    """Sites add a small link to headings and definitions; its sign is not part of the text."""
    for link in root.find_all("a"):
        sign = link.get_text()
        if sign and not sign.strip(_ANCHOR_SIGNS) and not link.find("img"):
            link.extract()


def _to_markdown(root: Tag) -> str:
    converter = MarkdownConverter(
        heading_style=ATX, escape_underscores=False, escape_asterisks=False, escape_misc=False
    )
    try:
        return str(converter.convert_soup(root))
    except RecursionError:  # nested hundreds of levels deep: keep the text without its structure
        return root.get_text("\n")


class HtmlParser:
    media_types = frozenset({MediaType.HTML})

    def parse(self, document: RawDocument) -> ParsedDocument:
        declared = EncodingDetector.find_declared_encoding(document.data, is_html=True)
        soup = BeautifulSoup(
            decode(document.data, declared).replace("&nbsp;", " ").replace("\xa0", " "),
            "html.parser",
        )
        title_tag = soup.title.get_text(" ", strip=True) if soup.title else ""
        root = _main_content(soup)
        has_heading = root.find("h1") is not None
        _remove_furniture(root)
        _remove_anchor_signs(root)
        markdown = _to_markdown(root)
        if not markdown.strip():
            raise NoTextFound(
                f"No text found in {document.uri}. Pages that need JavaScript to show their "
                "content cannot be read; pass the text itself instead."
            )
        title = None if has_heading else title_tag or None
        return parse_markdown(markdown.strip() + "\n", document.uri, title)
