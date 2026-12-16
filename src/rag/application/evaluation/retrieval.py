"""Ask every question of a set, and record what came back."""

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Protocol

from rag.domain.eval_types import EvalQuestion, PassageView, RetrievalOutcome, RetrievalReport
from rag.domain.metrics import CUTOFF, found_at, page_at, score_retrieval
from rag.domain.search_types import SearchOrigin, SearchQuery, SearchResult


class Searcher(Protocol):
    @property
    def config(self) -> dict[str, object]: ...

    def run(self, query: SearchQuery) -> SearchResult: ...


class RunRetrievalEval:
    def __init__(self, search: Searcher, top_k: int = CUTOFF) -> None:
        self._search = search
        self._top_k = top_k

    def run(
        self, set_name: str, questions: Sequence[EvalQuestion], *, commit: str, label: str = ""
    ) -> RetrievalReport:
        outcomes = tuple(self._ask(question) for question in questions)
        return RetrievalReport(
            set_name=set_name,
            commit=commit,
            label=label,
            created_at=datetime.now(UTC).replace(microsecond=0),
            config=self._search.config,
            scores=score_retrieval(outcomes),
            outcomes=outcomes,
        )

    def _ask(self, question: EvalQuestion) -> RetrievalOutcome:
        query = SearchQuery(text=question.question, top_k=self._top_k, origin=SearchOrigin.EVAL)
        result = self._search.run(query)
        return RetrievalOutcome(
            question=question,
            found_at=found_at(question, result.passages),
            page_at=page_at(question, result.passages),
            passages=tuple(
                PassageView(
                    source=passage.source_uri,
                    headings=passage.heading_path,
                    similarity=round(passage.similarity, 4),
                    text=passage.content,
                )
                for passage in result.passages
            ),
            weak_match=result.weak_match,
            best_similarity=max((item.similarity for item in result.passages), default=0.0),
            ms=result.timings_ms.get("total", 0.0),
        )
