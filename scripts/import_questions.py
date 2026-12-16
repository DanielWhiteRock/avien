"""Take over questions from an author who read the source files.

Text from `includes/` is shown on other pages, so its evidence is moved to the pages that show it.
Quotes that are in no chunk are reported, without the question.

python scripts/import_questions.py written/group-1.jsonl evals/groups/group-1.jsonl
"""

import sys
from pathlib import Path

from rag.domain.chunk_rules import SectionChunker
from rag.domain.eval_types import EvalQuestion, Evidence
from rag.domain.metrics import found_in
from rag.domain.types import MediaType, RawDocument, SourceKind
from rag.infrastructure.embedding.token_counter import BgeTokenCounter
from rag.infrastructure.parsers.clean import clean
from rag.infrastructure.parsers.rst import RstParser
from rag.infrastructure.reports.files import load_questions

DOCS = Path(".corpus")


def chunk_texts() -> dict[str, list[str]]:
    def read(uri: str) -> str | None:
        path = DOCS / uri
        return path.read_text() if path.is_file() else None

    counter = BgeTokenCounter(Path("models/bge-small-en-v1.5/tokenizer.json"))
    chunker = SectionChunker(counter, clean)
    found = {}
    for path in sorted((DOCS / "docs").rglob("*.rst")):
        uri = str(path.relative_to(DOCS))
        raw = RawDocument(
            uri=uri,
            kind=SourceKind.FILE,
            media_type=MediaType.RST,
            data=path.read_bytes(),
            collection="aiven-docs",
        )
        chunks = chunker.chunk(RstParser(read).parse(raw), MediaType.RST, uri)
        found[uri] = [chunk.content for chunk in chunks]
    return found


def shown_on(one: Evidence, chunks: dict[str, list[str]]) -> list[Evidence]:
    pages = chunks if one.uri.startswith("includes/") else [one.uri]
    return [
        Evidence(uri=uri, quote=one.quote)
        for uri in pages
        if any(found_in(one.quote, text) for text in chunks.get(uri, ()))
    ]


def main(source: Path, target: Path) -> int:
    chunks = chunk_texts()
    moved: list[EvalQuestion] = []
    problems = 0
    for question in load_questions(source):
        evidence: list[Evidence] = []
        for one in question.evidence:
            pages = shown_on(one, chunks)
            if not pages:
                problems += 1
                print(f"{question.id}: in no chunk of {one.uri}: {one.quote}")
            evidence += pages
        if question.answerable and not evidence:
            print(f"{question.id}: NO EVIDENCE LEFT")
            continue
        moved.append(question.model_copy(update={"evidence": tuple(dict.fromkeys(evidence))}))
    lines = [question.model_dump_json() for question in moved]
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(moved)} questions, {problems} quotes dropped")
    return problems


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])) > 0)
