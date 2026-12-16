"""Questions with known answers, and what a run over them found."""

from datetime import datetime
from typing import Literal, Self

from pydantic import model_validator

from rag.domain.types import FrozenModel

type Kind = Literal["parameter", "limit", "how_to", "concept", "cli"]


class Evidence(FrozenModel):
    uri: str
    quote: str
    """Copied exactly from the page."""


class EvalQuestion(FrozenModel):
    id: str
    question: str
    kind: Kind
    product: str
    answerable: bool
    evidence: tuple[Evidence, ...] = ()
    """Any one of them is enough."""
    key_facts: tuple[str, ...] = ()
    author: str
    reviewed_by: str | None = None

    @model_validator(mode="after")
    def _answer_is_complete(self) -> Self:
        if self.answerable and not (self.evidence and self.key_facts):
            raise ValueError("an answerable question needs evidence and key facts")
        return self


class PassageView(FrozenModel):
    source: str
    headings: tuple[str, ...]
    similarity: float
    text: str


class RetrievalOutcome(FrozenModel):
    question: EvalQuestion
    found_at: int | None
    """Place of the first passage that contains the evidence; None if none does."""
    page_at: int | None
    passages: tuple[PassageView, ...]
    weak_match: bool
    best_similarity: float
    ms: float


class Score(FrozenModel):
    value: float
    low: float
    high: float
    total: int


class RetrievalReport(FrozenModel):
    set_name: str
    commit: str
    label: str = ""
    created_at: datetime
    config: dict[str, object]
    scores: dict[str, Score]
    outcomes: tuple[RetrievalOutcome, ...]


class Comparison(FrozenModel):
    won: tuple[str, ...]
    lost: tuple[str, ...]
