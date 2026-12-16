import pytest

from rag.domain.metrics import compare, found_at, page_at, percentile, score_retrieval, wilson
from tests.unit.evaluation.samples import outcome, passage, question


def test_found_at_ignores_differences_in_white_space() -> None:
    wanted = question("q", ("a.md", "limit is\n   75 per GB"))
    passages = [passage("b.md", "x"), passage("a.md", "The limit  is 75\nper GB of memory")]
    assert found_at(wanted, passages) == 2


def test_found_at_needs_the_right_page_and_the_quote() -> None:
    wanted = question("q", ("a.md", "75 per GB"))
    assert found_at(wanted, [passage("b.md", "75 per GB"), passage("a.md", "other")]) is None
    assert page_at(wanted, [passage("b.md", "75 per GB"), passage("a.md", "other")]) == 2


def test_any_evidence_is_enough() -> None:
    wanted = question("q", ("a.md", "one"), ("b.md", "two"))
    assert found_at(wanted, [passage("b.md", "two")]) == 1


@pytest.mark.parametrize(
    ("successes", "total", "low", "high"),
    [(81, 90, 0.821, 0.946), (45, 45, 0.921, 1.0), (0, 10, 0.0, 0.278)],
)
def test_wilson_interval(successes: int, total: int, low: float, high: float) -> None:
    assert list(wilson(successes, total)) == pytest.approx([low, high], abs=5e-4)


def test_wilson_of_nothing() -> None:
    assert wilson(0, 0) == (0.0, 1.0)


def test_scores_leave_unanswerable_questions_out() -> None:
    scores = score_retrieval(
        [outcome("a", 1), outcome("b", 4), outcome("c", None), outcome("n", None, answerable=False)]
    )
    assert scores["evidence@1"].value == pytest.approx(1 / 3)
    assert scores["evidence@5"].value == pytest.approx(2 / 3)
    assert scores["evidence@8"].total == 3
    assert scores["mrr"].value == pytest.approx((1 + 1 / 4 + 0) / 3)


def test_page_score_shows_a_chunking_problem() -> None:
    scores = score_retrieval([outcome("a", None, page=2)])
    assert (scores["evidence@8"].value, scores["page@8"].value) == (0, 1)


def test_compare_lists_wins_and_losses() -> None:
    before = [outcome("a", None), outcome("b", 2), outcome("c", 3), outcome("d", 12)]
    after = [outcome("a", 1), outcome("b", None), outcome("c", 8), outcome("d", 12)]
    result = compare(before, after)
    assert (result.won, result.lost) == (("a",), ("b",))


def test_compare_refuses_different_questions() -> None:
    with pytest.raises(ValueError, match="different questions"):
        compare([outcome("a", 1)], [outcome("b", 1)])


def test_percentile() -> None:
    assert percentile([], 0.5) == 0
    assert percentile([30, 10, 20], 0.5) == 20
    assert percentile(list(range(1, 101)), 0.95) == 95
