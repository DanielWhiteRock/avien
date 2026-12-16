"""What would a reranker add to the search that we ship?

The candidates come from the running app, so they are exactly what Claude would get.
The rerankers run here, because they are not part of the image.

python scripts/compare_reranker.py evals/golden.jsonl evals/groups/group-1.jsonl
"""

import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np
import onnxruntime
from tokenizers import Tokenizer, Truncation

from rag.domain.eval_types import EvalQuestion
from rag.domain.metrics import found_in, percentile
from rag.infrastructure.reports.files import load_questions

type Found = dict[str, str]
RERANKERS = {
    "MiniLM-L6": "cross-encoder/ms-marco-MiniLM-L-6-v2",
    "MiniLM-L2": "cross-encoder/ms-marco-MiniLM-L-2-v2",
}
IN_APP = """
import json, sys
from rag.domain.search_types import SearchOrigin, SearchQuery
from rag.entrypoints.settings import Settings
from rag.entrypoints.wiring import Container
search = Container(Settings()).search
for text in json.load(sys.stdin):
    result = search.run(SearchQuery(text=text, top_k=20, origin=SearchOrigin.EVAL))
    print("@" + json.dumps([
        {"uri": p.source_uri, "content": p.content,
         "text": " > ".join(p.heading_path) + "\\n" + p.content}
        for p in result.passages
    ]))
"""


def candidates(asked: list[EvalQuestion]) -> list[list[Found]]:
    done = subprocess.run(
        ["docker", "exec", "-i", "aiven-rag-app", "python", "-c", IN_APP],
        input=json.dumps([one.question for one in asked]),
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    return [json.loads(line[1:]) for line in done.stdout.splitlines() if line.startswith("@")]


class Reranker:
    def __init__(self, repository: str) -> None:
        folder = Path("models") / repository.split("/")[1]
        folder.mkdir(parents=True, exist_ok=True)
        for name, remote in (("model.onnx", "onnx/model.onnx"), ("tokenizer.json",) * 2):
            if not (folder / name).is_file():
                url = f"https://huggingface.co/{repository}/resolve/main/{remote}"
                urllib.request.urlretrieve(url, folder / name)
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 4
        self._session = onnxruntime.InferenceSession(str(folder / "model.onnx"), options)
        self._tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json")).compile()

    def order(self, question: str, found: list[Found]) -> list[Found]:
        pairs = [(question, one["text"]) for one in found]
        rows = self._tokenizer.encode_batch(pairs, truncation=Truncation(512), padding=None)
        width = max(len(row.ids) for row in rows)

        def padded(values: list[list[int]]) -> np.ndarray:
            return np.array([one + [0] * (width - len(one)) for one in values], dtype=np.int64)

        given = {
            "input_ids": padded([list(row.ids) for row in rows]),
            "attention_mask": padded([[1] * len(row.ids) for row in rows]),
            "token_type_ids": padded([list(row.type_ids) for row in rows]),
        }
        (scores,) = self._session.run(None, given)
        return [found[index] for index in np.argsort(-scores[:, 0])]


def place(question: EvalQuestion, found: list[Found]) -> int:
    wanted = question.evidence
    for rank, one in enumerate(found[:8], start=1):
        if any(e.uri == one["uri"] and found_in(e.quote, one["content"]) for e in wanted):
            return rank
    return 99


def show(name: str, places: list[int], times: list[float]) -> None:
    scores = [f"top {cut} {sum(p <= cut for p in places)}/{len(places)}" for cut in (1, 3, 8)]
    mrr = sum(1 / p for p in places if p <= 8) / len(places)
    cost = [f"p{round(q * 100)} +{percentile(times, q):.0f} ms" for q in (0.5, 0.95) if times]
    print(f"{name:20}", *scores, f"mrr {mrr:.2f}", *cost, sep="  ", flush=True)


def main() -> None:
    rerankers = {name: Reranker(repository) for name, repository in RERANKERS.items()}
    for path in map(Path, sys.argv[1:]):
        asked = [one for one in load_questions(path) if one.answerable]
        found = candidates(asked)
        print(f"-- {path.stem}, {len(asked)} questions")
        show("as shipped", [place(q, f) for q, f in zip(asked, found, strict=True)], [])
        for name, reranker in rerankers.items():
            for depth in (8, 20):
                places, times = [], []
                for question, one in zip(asked, found, strict=True):
                    started = time.perf_counter()
                    ordered = reranker.order(question.question, one[:depth])
                    times.append((time.perf_counter() - started) * 1000)
                    places.append(place(question, ordered))
                show(f"{name}, top {depth}", places, times)


if __name__ == "__main__":
    main()
