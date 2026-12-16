"""Compare models and chunk sizes on the golden questions, in memory, without a database.

uv run python scripts/compare_models.py          downloads two extra models to models/ (git-ignored)
"""

import sys
import time
import urllib.request
from pathlib import Path

import numpy as np
import onnxruntime
from tokenizers import Tokenizer, Truncation

from rag.domain.chunk_rules import SectionChunker
from rag.domain.eval_types import EvalQuestion
from rag.domain.metrics import found_in, percentile
from rag.domain.types import Chunk, MediaType, RawDocument, SourceKind
from rag.infrastructure.embedding.onnx import OnnxEmbedder
from rag.infrastructure.embedding.token_counter import BgeTokenCounter
from rag.infrastructure.parsers.clean import clean
from rag.infrastructure.parsers.registry import build_parsers
from rag.infrastructure.reports.files import load_questions

type Indexed = list[tuple[str, Chunk]]
DOCS = Path(".corpus")
BASE = Path("models/bge-base-en-v1.5")
SMALL = ("BAAI/bge-small-en-v1.5", Path("models/bge-small-en-v1.5"))
RERANKER = ("cross-encoder/ms-marco-MiniLM-L-6-v2", Path("models/ms-marco-MiniLM-L-6-v2"))


def download(repository: str, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name, remote in (("model.onnx", "onnx/model.onnx"), ("tokenizer.json", "tokenizer.json")):
        if not (folder / name).is_file():
            url = f"https://huggingface.co/{repository}/resolve/main/{remote}"
            urllib.request.urlretrieve(url, folder / name)
    return folder


def chunk_docs(cap: int) -> Indexed:
    def read(uri: str) -> str | None:
        path = DOCS / uri
        return path.read_text() if path.is_file() else None

    parsers = build_parsers(read)
    chunker = SectionChunker(BgeTokenCounter(BASE / "tokenizer.json"), clean, max_tokens=cap)
    found: Indexed = []
    merged: set[str] = set()
    for path in sorted(DOCS.rglob("*")):
        kind = {".rst": MediaType.RST, ".md": MediaType.MARKDOWN}.get(path.suffix)
        if kind is None or ".git" in path.relative_to(DOCS).parts:
            continue
        uri = str(path.relative_to(DOCS))
        document = parsers[kind].parse(
            RawDocument(
                uri=uri,
                kind=SourceKind.FILE,
                media_type=kind,
                data=path.read_bytes(),
                collection="aiven-docs",
            )
        )
        merged |= document.included
        found += [(uri, chunk) for chunk in chunker.chunk(document, kind, uri)]
    return [(uri, chunk) for uri, chunk in found if uri not in merged]


def rank(question: EvalQuestion, chunks: Indexed, order: list[int]) -> int | None:
    for place, index in enumerate(order, start=1):
        uri, chunk = chunks[index]
        if any(one.uri == uri and found_in(one.quote, chunk.content) for one in question.evidence):
            return place
    return None


def show(name: str, questions: list[EvalQuestion], ranks: list[int | None], note: str) -> None:
    hits = sum((one or 99) <= 8 for one in ranks)
    mrr = sum(1 / one for one in ranks if one and one <= 8) / len(ranks)
    missed = [q.id for q, one in zip(questions, ranks, strict=True) if (one or 99) > 8]
    print(f"{name:22} {hits}/{len(ranks)}  mrr {mrr:.2f}  {note}  missed {missed}", flush=True)


def nearest(embedder: OnnxEmbedder, chunks: Indexed, asked: list[EvalQuestion]) -> list[list[int]]:
    matrix = np.array(embedder.embed_passages([chunk.embed_text for _, chunk in chunks]))
    queries = np.array([embedder.embed_query(one.question) for one in asked])
    return [list(np.argsort(-row)[:50]) for row in queries @ matrix.T]


def rerank(folder: Path, query: str, chunks: Indexed, order: list[int]) -> list[int]:
    tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json")).compile()
    pairs = [(query, chunks[index][1].embed_text) for index in order]
    rows = tokenizer.encode_batch(pairs, truncation=Truncation(512), padding=None)
    width = max(len(row.ids) for row in rows)

    def padded(values: list[list[int]]) -> np.ndarray:
        return np.array([value + [0] * (width - len(value)) for value in values], dtype=np.int64)

    given = {
        "input_ids": padded([list(row.ids) for row in rows]),
        "attention_mask": padded([[1] * len(row.ids) for row in rows]),
        "token_type_ids": padded([list(row.type_ids) for row in rows]),
    }
    (scores,) = SESSION.run(None, given)
    return [order[index] for index in np.argsort(-scores[:, 0])]


if __name__ == "__main__":
    only = sys.argv[1:]  # names of the runs; all without arguments
    asked = [one for one in load_questions(Path("evals/golden.jsonl")) if one.answerable]
    small = OnnxEmbedder(download(*SMALL), 4)
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 4
    SESSION = onnxruntime.InferenceSession(str(download(*RERANKER) / "model.onnx"), options)
    for cap, name, embedder in (
        (450, "small, cap 450", small),
        (450, "base, cap 450", OnnxEmbedder(BASE, 4)),
        (256, "small, cap 256", small),
    ):
        if only and name not in only:
            continue
        chunks = chunk_docs(cap)
        started = time.perf_counter()
        orders = nearest(embedder, chunks, asked)
        took = time.perf_counter() - started
        ranks = [rank(q, chunks, order) for q, order in zip(asked, orders, strict=True)]
        show(name, asked, ranks, f"{len(chunks)} chunks in {took:.0f} s")
        if name != "base, cap 450":
            continue
        for depth in (20, 50):
            times, ranks = [], []
            for question, order in zip(asked, orders, strict=True):
                started = time.perf_counter()
                best = rerank(RERANKER[1], question.question, chunks, order[:depth])
                times.append((time.perf_counter() - started) * 1000)
                ranks.append(rank(question, chunks, best))
            show(f"reranked top {depth}", asked, ranks, f"p95 +{percentile(times, 0.95):.0f} ms")
