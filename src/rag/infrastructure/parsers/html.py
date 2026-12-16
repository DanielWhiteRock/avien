"""Web pages: the main content, as Markdown."""

from bs4 import BeautifulSoup, Tag
from markdownify import ATX, MarkdownConverter

from rag.domain.errors import NoTextFound
from rag.domain.types import MediaType, ParsedDocument, RawDocument
from rag.infrastructure.parsers.decode import decode
from rag.infrastructure.parsers.markdown import parse_markdown

_FURNITURE = [
    "nav", "header", "footer", "aside", "script", "style", "noscript", "template",
    "svg", "form", "button", "iframe",
]  # fmt: skip


def _main_content(soup: BeautifulSoup) -> Tag:
    for name in ("main", "article"):
        found = soup.find(name)
        if isinstance(found, Tag) and found.get_text(strip=True):
            return found
    return soup.body or soup


def _remove_furniture(root: Tag) -> None:
    for tag in root.find_all(_FURNITURE):
        if tag.name == "header" and tag.find("h1"):
            continue
        tag.extract()


class HtmlParser:
    media_types = frozenset({MediaType.HTML})

    def parse(self, document: RawDocument) -> ParsedDocument:
        soup = BeautifulSoup(decode(document.data), "html.parser")
        title_tag = soup.title.get_text(" ", strip=True) if soup.title else ""
        root = _main_content(soup)
        has_heading = root.find("h1") is not None
        _remove_furniture(root)
        markdown = MarkdownConverter(
            heading_style=ATX, escape_underscores=False, escape_asterisks=False, escape_misc=False
        ).convert_soup(root)
        if not markdown.strip():
            raise NoTextFound(
                f"No text found in {document.uri}. Pages that need JavaScript to show their "
                "content cannot be read; pass the text itself instead."
            )
        title = None if has_heading else title_tag or None
        return parse_markdown(markdown.strip() + "\n", document.uri, title)
