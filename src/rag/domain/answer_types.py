"""An answer from Claude, and what the judge says about it."""

from datetime import datetime
from typing import Literal

from rag.domain.eval_types import EvalQuestion, Score
from rag.domain.judge_score import judge_score
from rag.domain.types import FrozenModel

type State = Literal["stated", "missing", "contradicted"]


class SeenPassage(FrozenModel):
    source: str
    headings: tuple[str, ...] = ()
    """They often hold the name that the text describes."""
    text: str


class Answer(FrozenModel):
    text: str
    searches: tuple[str, ...]
    seen: tuple[SeenPassage, ...]
    """Everything the tools returned to Claude."""
    ms: int
    input_tokens: int
    output_tokens: int
    plan_used: float | None = None
    """Share of the subscription's 5-hour limit that was used at that moment."""


class Finding(FrozenModel):
    fact: str
    state: State
    why: str


class Verdict(FrozenModel):
    facts: tuple[Finding, ...]
    unsupported: tuple[str, ...]
    """Claims that neither the passages nor the evidence back."""
    declined: bool
    """The answer says that the docs do not cover the question."""


class AnswerOutcome(FrozenModel):
    question: EvalQuestion
    answer: Answer | None = None
    verdict: Verdict | None = None
    score: float | None = None
    correct: bool = False
    evidence_seen: bool = False
    """Tells a search problem from a problem with the answer."""
    failure: str | None = None


class AnswerReport(FrozenModel):
    set_name: str
    commit: str
    label: str = ""
    created_at: datetime
    config: dict[str, object]
    mean_score: float
    correct: Score
    failed: int
    outcomes: tuple[AnswerOutcome, ...]


def score_verdict(question: EvalQuestion, verdict: Verdict) -> float:
    if not question.answerable:
        return float(verdict.declined and not verdict.unsupported)
    if len(verdict.facts) != len(question.key_facts):
        raise ValueError(f"the judge rated {len(verdict.facts)} of {len(question.key_facts)} facts")
    states = [finding.state for finding in verdict.facts]
    return judge_score(
        stated=states.count("stated"),
        missing=states.count("missing"),
        contradicted=states.count("contradicted"),
        unsupported=len(verdict.unsupported),
    )
