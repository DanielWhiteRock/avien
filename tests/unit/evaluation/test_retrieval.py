from rag.application.evaluation.retrieval import RunRetrievalEval
from rag.domain.eval_types import EvalQuestion
from rag.domain.search_types import Passage, SearchOrigin, SearchQuery, SearchResult
from tests.unit.evaluation.samples import passage, question


class Search:
    config: dict[str, object] = {"reranker": "none"}  # noqa: RUF012

    def __init__(self, answers: dict[str, list[Passage]]) -> None:
        self.answers = answers
        self.queries: list[SearchQuery] = []

    def run(self, query: SearchQuery) -> SearchResult:
        self.queries.append(query)
        found = tuple(self.answers.get(query.text, []))
        return SearchResult(
            search_id=passage("x", "x").chunk_id, passages=found, weak_match=not found,
            timings_ms={"total": 12.5},
        )  # fmt: skip


QUESTIONS: list[EvalQuestion] = [
    question("q1"),
    question("q2"),
    question("none", answerable=False, evidence=[]),
]


def test_report_holds_everything_needed_to_read_it_elsewhere() -> None:
    search = Search({"q1?": [passage("a.md", "the answer is 42", similarity=0.7)]})
    report = RunRetrievalEval(search).run("golden", QUESTIONS, commit="abc-dirty", label="first")
    assert (report.set_name, report.commit, report.label) == ("golden", "abc-dirty", "first")
    assert report.config == {"reranker": "none"}
    assert report.scores["evidence@8"].value == 0.5
    first, second, unanswerable = report.outcomes
    assert (first.found_at, first.best_similarity, first.ms) == (1, 0.7, 12.5)
    assert first.passages[0].text == "the answer is 42"
    assert (second.found_at, second.weak_match) == (None, True)
    assert unanswerable.found_at is None


def test_evaluation_searches_are_marked_and_return_what_claude_gets() -> None:
    search = Search({})
    RunRetrievalEval(search, top_k=8).run("golden", QUESTIONS, commit="abc")
    assert {query.origin for query in search.queries} == {SearchOrigin.EVAL}
    assert {query.top_k for query in search.queries} == {8}
