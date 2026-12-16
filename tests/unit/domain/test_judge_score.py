import pytest
from pydantic import ValidationError

from rag.domain.answer_types import Finding, Verdict, score_verdict
from rag.domain.judge_score import judge_score
from tests.unit.evaluation.samples import question


@pytest.mark.parametrize(
    ("counts", "score"),
    [((3, 0, 0, 0), 1.0), ((2, 1, 0, 0), 0.8), ((1, 0, 1, 0), 0.5), ((0, 1, 0, 0), 0.0)],
)
def test_judge_score(counts: tuple[int, int, int, int], score: float) -> None:
    assert judge_score(*counts) == score


def test_nothing_to_score_is_an_error() -> None:
    with pytest.raises(ValueError, match="nothing"):
        judge_score(0, 0, 0, 0)


def verdict(*states: str, unsupported: tuple[str, ...] = (), declined: bool = False) -> Verdict:
    findings = [Finding(fact=f"f{i}", state=state, why="") for i, state in enumerate(states)]
    return Verdict(facts=tuple(findings), unsupported=unsupported, declined=declined)


def test_score_counts_facts_and_invented_claims() -> None:
    assert score_verdict(question("q"), verdict("stated")) == 1
    assert score_verdict(question("q"), verdict("stated", unsupported=("x",))) == pytest.approx(
        2 / 3
    )


def test_a_judge_that_skips_a_fact_is_not_trusted() -> None:
    with pytest.raises(ValueError, match="1 of 2"):
        score_verdict(question("q", key_facts=["a", "b"]), verdict("stated"))


@pytest.mark.parametrize(
    ("declined", "unsupported", "score"), [(True, (), 1), (True, ("x",), 0), (False, (), 0)]
)
def test_unanswerable_question(declined: bool, unsupported: tuple[str, ...], score: int) -> None:
    wanted = question("q", answerable=False, evidence=[], key_facts=[])
    assert score_verdict(wanted, verdict(declined=declined, unsupported=unsupported)) == score


def test_unknown_state_is_refused() -> None:
    with pytest.raises(ValidationError):
        verdict("perhaps")
