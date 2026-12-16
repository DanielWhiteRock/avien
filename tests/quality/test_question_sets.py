"""A question with a wrong answer key would measure the key, not the search."""

from pathlib import Path

import pytest

from rag.domain.eval_types import EvalQuestion
from rag.domain.metrics import found_in
from rag.infrastructure.reports.files import load_questions
from tests.quality.test_corpus_chunks import Page, pages  # noqa: F401  (a fixture)

EVALS = Path(__file__).parents[2] / "evals"
SIZES = {"golden": (45, 5), "heldout": (90, 10)}


@pytest.fixture(params=SIZES)
def questions(request: pytest.FixtureRequest) -> list[EvalQuestion]:
    path = EVALS / f"{request.param}.jsonl"
    if not path.is_file():
        pytest.skip(f"{path.name} is not written yet")
    loaded = load_questions(path)
    answerable = sum(question.answerable for question in loaded)
    assert (answerable, len(loaded) - answerable) == SIZES[request.param]
    return loaded


def test_ids_and_questions_are_unique(questions: list[EvalQuestion]) -> None:
    assert len({question.id for question in questions}) == len(questions)
    assert len({question.question.lower() for question in questions}) == len(questions)


def test_every_quote_is_in_one_chunk_of_its_page(
    questions: list[EvalQuestion],
    pages: dict[str, Page],  # noqa: F811
) -> None:
    wrong = [
        (question.id, evidence.uri)
        for question in questions
        for evidence in question.evidence
        if not any(found_in(evidence.quote, chunk.content) for chunk in pages[evidence.uri].chunks)
    ]
    assert wrong == []


def test_held_out_pages_are_not_golden_pages(pages: dict[str, Page]) -> None:  # noqa: F811
    if not (EVALS / "heldout.jsonl").is_file():
        pytest.skip("the held-out set is written after the build is frozen")

    def quoted(name: str) -> set[tuple[str, str]]:
        return {
            # Parameter pages are shared, because there are only 14; their sections are not.
            (one.uri, one.quote if one.uri.endswith("advanced-params.rst") else "")
            for question in load_questions(EVALS / f"{name}.jsonl")
            for one in question.evidence
        }

    assert quoted("golden") & quoted("heldout") == set()
