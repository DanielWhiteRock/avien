"""A question with a wrong answer key would measure the key, not the search."""

from itertools import combinations
from pathlib import Path

import numpy as np
import pytest

from rag.domain.eval_types import EvalQuestion
from rag.domain.metrics import found_in
from rag.infrastructure.embedding.onnx import OnnxEmbedder
from rag.infrastructure.reports.files import load_questions
from tests.quality.test_corpus_chunks import Page, pages  # noqa: F401  (a fixture)

EVALS = Path(__file__).parents[2] / "evals"
SIZES = {"golden": (45, 5), "heldout": (90, 10)}
GROUPS = sorted(path.stem for path in (EVALS / "groups").glob("group-?.jsonl"))
SAME_QUESTION = 0.9  # similarity; most different questions about one product stay below 0.85
READ_AND_DIFFERENT = {
    ("golden-012", "heldout-028"),  # no primary key; adding one runs out of log space
    ("group-2-09", "heldout-043"),  # how to turn it on; does it work for compacted topics
    ("group-4-03", "heldout-068"),  # two products
    ("heldout-022", "heldout-048"),  # which plans have it; what it costs
    ("heldout-037", "heldout-044"),  # the size that is rejected; the size that is warned about
}


def path_of(name: str) -> Path:
    return EVALS / ("groups" if name.startswith("group") else "") / f"{name}.jsonl"


@pytest.fixture(params=[*SIZES, *GROUPS])
def questions(request: pytest.FixtureRequest) -> list[EvalQuestion]:
    path = path_of(request.param)
    if not path.is_file():
        pytest.skip(f"{path.name} is not written yet")
    loaded = load_questions(path)
    answerable = sum(question.answerable for question in loaded)
    expected = SIZES.get(request.param, (9, 1))
    assert (answerable, len(loaded) - answerable) == expected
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


def evidence(name: str) -> set[tuple[str, str]]:
    return {
        # Parameter pages are shared, because there are only 14; their sections are not.
        (one.uri, one.quote if one.uri.endswith("advanced-params.rst") else "")
        for question in load_questions(path_of(name))
        for one in question.evidence
    }


def written() -> list[str]:
    return [name for name in (*SIZES, *GROUPS) if path_of(name).is_file()]


def test_no_set_repeats_the_evidence_of_golden() -> None:
    repeated = {name: evidence("golden") & evidence(name) for name in written()[1:]}
    assert {name: both for name, both in repeated.items() if both} == {}


def test_no_question_is_asked_twice_in_other_words(model_dir: Path) -> None:
    asked = [question for name in written() for question in load_questions(path_of(name))]
    vectors = OnnxEmbedder(model_dir, threads=4).embed_passages([one.question for one in asked])
    similarity = np.array(vectors) @ np.array(vectors).T
    pairs = [
        (asked[a].id, asked[b].id, round(float(similarity[a, b]), 2))
        for a, b in combinations(range(len(asked)), 2)
        if similarity[a, b] >= SAME_QUESTION
        and tuple(sorted((asked[a].id, asked[b].id))) not in READ_AND_DIFFERENT
    ]
    assert pairs == []
