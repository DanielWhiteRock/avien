"""Draw the pages and sections that questions are written about, so that nobody picks them by hand.

python scripts/sample_pages.py --seed 20261216 --parameters 13 --other 32 > evals/golden_pages.json
"""

import argparse
import json
import random
import re
from collections import defaultdict
from pathlib import Path

from rag.domain.chunk_rules import SectionChunker
from rag.domain.types import MediaType, RawDocument, SourceKind
from rag.infrastructure.embedding.token_counter import BgeTokenCounter
from rag.infrastructure.parsers.clean import clean
from rag.infrastructure.parsers.rst import RstParser

type Draw = dict[str, object]
MIN_TOKENS = 45
LIMIT = re.compile(
    r"\b(limit\w*|maximum|minimum|at most|up to|at least|retention|by default)\b[^.]{0,80}\d"
    r"|\d[^.]{0,80}\b(limit\w*|maximum|minimum|at most|at least|retention)\b",
    re.IGNORECASE,
)


def product_of(uri: str) -> str:
    parts = uri.split("/")
    return parts[2] if parts[1] == "products" and len(parts) > 3 else parts[1]


def sections(docs: Path) -> tuple[dict[str, list[str]], list[tuple[str, str]]]:
    """Headings of every section with enough text, per published page; and which state a limit."""

    def read(uri: str) -> str | None:
        path = docs / uri
        return path.read_text() if path.is_file() else None

    parser = RstParser(read)
    chunker = SectionChunker(
        BgeTokenCounter(Path("models/bge-small-en-v1.5/tokenizer.json")), clean
    )
    found: dict[str, list[str]] = {}
    limits: set[tuple[str, str]] = set()
    for path in sorted((docs / "docs").rglob("*.rst")):
        uri = str(path.relative_to(docs))
        raw = RawDocument(
            uri=uri,
            kind=SourceKind.FILE,
            media_type=MediaType.RST,
            data=path.read_bytes(),
            collection="aiven-docs",
        )
        chunks = chunker.chunk(parser.parse(raw), MediaType.RST, uri)
        headings = {" > ".join(c.heading_path) for c in chunks if c.token_count >= MIN_TOKENS}
        if headings:
            found[uri] = sorted(headings)
        for chunk in chunks:
            if LIMIT.search(chunk.content):
                limits.add((uri, " > ".join(chunk.heading_path)))
    return found, sorted(limits)


def spread(pages: list[str], count: int, rng: random.Random) -> list[str]:
    """Take turns between products, larger ones more often, so that small ones are included."""
    groups: defaultdict[str, list[str]] = defaultdict(list)
    for uri in pages:
        groups[product_of(uri)].append(uri)
    for group in groups.values():
        rng.shuffle(group)
    drawn: list[str] = []
    for product in sorted(groups):
        drawn.append(groups[product].pop())
    rest = [uri for product in sorted(groups) for uri in groups[product]]
    rng.shuffle(drawn)
    return (drawn + rng.sample(rest, max(0, count - len(drawn))))[:count]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docs", type=Path, default=Path(".corpus"))
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--parameters", type=int, required=True)
    parser.add_argument("--limits", type=int, required=True)
    parser.add_argument("--other", type=int, required=True)
    parser.add_argument("--exclude", type=Path, nargs="*", default=[])
    args = parser.parse_args()
    rng = random.Random(args.seed)
    taken: set[tuple[object, object]] = set()
    for path in args.exclude:
        taken |= {(one["uri"], one["section"]) for one in json.loads(path.read_text())["pages"]}
    taken_pages = {uri for uri, _ in taken}
    found, stating_limits = sections(args.docs)
    reference = [uri for uri in found if uri.endswith("advanced-params.rst")]
    # There are only 14 parameter pages, so for them a section is not reused, for others a page.
    choices = [
        (uri, section) for uri in reference for section in found[uri] if (uri, section) not in taken
    ]
    rng.shuffle(choices)
    per_page = {uri: [one for one in choices if one[0] == uri] for uri in reference}
    parameters: list[tuple[str, str]] = []
    while len(parameters) < args.parameters:
        for uri in rng.sample(reference, len(reference)):
            if per_page[uri] and len(parameters) < args.parameters:
                parameters.append(per_page[uri].pop())
    others = [uri for uri in found if uri not in reference and uri not in taken_pages]
    drawn = parameters + [(uri, rng.choice(found[uri])) for uri in spread(others, args.other, rng)]
    used = taken_pages | {uri for uri, _ in drawn} | set(reference)
    rng.shuffle(stating_limits)
    for uri, section in stating_limits:
        if uri not in used and len(drawn) < args.parameters + args.other + args.limits:
            used.add(uri)
            drawn.append((uri, section))
    pages: list[Draw] = [
        {"uri": uri, "section": section, "product": product_of(uri)} for uri, section in drawn
    ]
    print(json.dumps({"seed": args.seed, "pages": pages}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
