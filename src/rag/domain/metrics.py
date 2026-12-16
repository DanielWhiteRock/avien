"""How good a search was, and how sure we can be about it."""

import math
from collections.abc import Callable, Sequence

from rag.domain.eval_types import Comparison, EvalQuestion, RetrievalOutcome, Score
from rag.domain.search_types import Passage

HEADLINE = "evidence@8"
CUTOFF = 8
_Z = 1.959964  # 95%


def _squeeze(text: str) -> str:
    return " ".join(text.split())


def found_in(quote: str, text: str) -> bool:
    """Whether the text contains the quote, whatever the line breaks."""
    return _squeeze(quote) in _squeeze(text)


def found_at(question: EvalQuestion, passages: Sequence[Passage]) -> int | None:
    for rank, passage in enumerate(passages, start=1):
        for evidence in question.evidence:
            if evidence.uri == passage.source_uri and found_in(evidence.quote, passage.content):
                return rank
    return None


def page_at(question: EvalQuestion, passages: Sequence[Passage]) -> int | None:
    pages = {evidence.uri for evidence in question.evidence}
    ranks = (rank for rank, item in enumerate(passages, start=1) if item.source_uri in pages)
    return next(ranks, None)


def wilson(successes: float, total: int) -> tuple[float, float]:
    """95% interval of a share. Unlike the simple formula it holds for few questions."""
    if total == 0:
        return 0.0, 1.0
    share = successes / total
    centre = share + _Z**2 / (2 * total)
    spread = _Z * math.sqrt(share * (1 - share) / total + _Z**2 / (4 * total**2))
    scale = 1 + _Z**2 / total
    return max(0.0, (centre - spread) / scale), min(1.0, (centre + spread) / scale)


def share_score(successes: int, total: int) -> Score:
    low, high = wilson(successes, total)
    return Score(value=successes / total if total else 0.0, low=low, high=high, total=total)


def score_retrieval(outcomes: Sequence[RetrievalOutcome]) -> dict[str, Score]:
    asked = [outcome for outcome in outcomes if outcome.question.answerable]

    def share(place: Callable[[RetrievalOutcome], int | None], cutoff: int) -> Score:
        return share_score(sum((place(one) or cutoff + 1) <= cutoff for one in asked), len(asked))

    scores = {f"evidence@{k}": share(lambda one: one.found_at, k) for k in (1, 3, 5, 8)}
    scores["page@8"] = share(lambda one: one.page_at, CUTOFF)
    total = sum(1 / one.found_at for one in asked if one.found_at)
    mean = total / len(asked) if asked else 0.0
    # A mean of reciprocal ranks is not a share, so it gets no interval.
    scores["mrr"] = Score(value=mean, low=mean, high=mean, total=len(asked))
    return scores


def compare(before: Sequence[RetrievalOutcome], after: Sequence[RetrievalOutcome]) -> Comparison:
    """Questions that a change fixed, and those it broke."""

    def passed(outcomes: Sequence[RetrievalOutcome]) -> dict[str, bool]:
        return {one.question.id: (one.found_at or CUTOFF + 1) <= CUTOFF for one in outcomes}

    old, new = passed(before), passed(after)
    if old.keys() != new.keys():
        raise ValueError("the two reports are about different questions")
    return Comparison(
        won=tuple(sorted(key for key in old if new[key] and not old[key])),
        lost=tuple(sorted(key for key in old if old[key] and not new[key])),
    )


def percentile(values: Sequence[float], share: float) -> float:
    if not values:
        return 0.0
    return sorted(values)[max(0, math.ceil(share * len(values)) - 1)]
