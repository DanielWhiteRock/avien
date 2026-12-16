"""Compare ways to search, on the golden questions, in a database of their own.

docker run -d --name rag-experiments -e POSTGRES_PASSWORD=x -p 55432:5432 pgvector/pgvector:pg16
uv run python scripts/experiments.py postgresql://postgres:x@localhost:55432/postgres
"""

import argparse
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from rag.application.evaluation.retrieval import RunRetrievalEval
from rag.application.search import NoReranker, SearchKnowledge
from rag.domain.eval_types import RetrievalReport
from rag.domain.fusion import ReciprocalRankFusion
from rag.domain.ingest_types import IngestOrigin, IngestTarget
from rag.domain.metrics import HEADLINE, compare, percentile
from rag.entrypoints.settings import Settings
from rag.entrypoints.wiring import Container
from rag.infrastructure.postgres.migrate import migrate
from rag.infrastructure.postgres.retrievers import (
    IdentifierRetriever,
    KeywordRetriever,
    VectorRetriever,
)
from rag.infrastructure.reports.files import ReportFiles, load_questions


@dataclass(frozen=True)
class Variant:
    retrievers: Sequence[type]
    weights: dict[str, float] = field(default_factory=dict)


ALL = (VectorRetriever, KeywordRetriever, IdentifierRetriever)
VARIANTS = {
    "equal_weights": Variant(ALL),
    "vector_only": Variant((VectorRetriever,)),
    "keyword_only": Variant((KeywordRetriever,)),
    "no_identifiers": Variant((VectorRetriever, KeywordRetriever), {"keyword": 0.3}),
    "no_keywords": Variant((VectorRetriever, IdentifierRetriever)),
    "keywords_0.7": Variant(ALL, {"keyword": 0.7}),
    "keywords_0.5": Variant(ALL, {"keyword": 0.5}),
    "hybrid": Variant(ALL, {"keyword": 0.3}),  # what is shipped
    "both_0.5": Variant(ALL, {"keyword": 0.5, "identifier": 0.5}),
    "both_0.3": Variant(ALL, {"keyword": 0.3, "identifier": 0.3}),
}


def prepare(url: str) -> Container:
    migrate(url)
    container = Container(
        Settings(
            database_url=url,
            docs_dir=Path(".corpus").resolve(),
            model_dir=Path("models/bge-small-en-v1.5"),
            seed_dir=Path("seeds/embeddings"),
        )
    )
    target = IngestTarget(path=str(container.settings.docs_dir))
    container.ingest([container.seed()]).run(target, IngestOrigin.SETUP)
    return container


def run(container: Container, name: str, variant: Variant, commit: str) -> RetrievalReport:
    search = SearchKnowledge(
        embedder=container.embedder,
        retrievers=[retriever(container.database) for retriever in variant.retrievers],
        fusion=ReciprocalRankFusion(weights=variant.weights),
        reranker=NoReranker(),
        passages=container.sources,
        traces=container.traces,
        weak_below=0,
    )
    questions = load_questions(Path("evals/golden.jsonl"))
    return RunRetrievalEval(search).run("golden", questions, commit=commit, label=name)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database_url")
    parser.add_argument("--save", type=Path, help="folder for the reports")
    parser.add_argument("--only", nargs="*", choices=VARIANTS, default=list(VARIANTS))
    args = parser.parse_args()
    git = ["git", "describe", "--always", "--dirty", "--exclude=*"]
    commit = subprocess.run(git, check=True, capture_output=True, text=True).stdout.strip()
    container = prepare(args.database_url)
    container.embedder.warm_up()
    first: RetrievalReport | None = None
    for name in args.only:
        report = run(container, name, VARIANTS[name], commit)
        first = first or report
        changed = compare(first.outcomes, report.outcomes)
        scores = "  ".join(f"{key} {score.value:.2f}" for key, score in report.scores.items())
        times = [outcome.ms for outcome in report.outcomes]
        print(f"{name:16} {scores}  p95 {percentile(times, 0.95):.0f} ms")
        print(f"{'':16} won {' '.join(changed.won) or '-'}; lost {' '.join(changed.lost) or '-'}")
        if args.save:
            ReportFiles(args.save).save(report)
    print(f"compared by {HEADLINE} with {args.only[0]}")
    container.close()


if __name__ == "__main__":
    main()
