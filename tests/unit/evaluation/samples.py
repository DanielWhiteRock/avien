"""Hand-made questions, passages and reports."""

from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import uuid4

from rag.domain.eval_types import (
    EvalQuestion,
    Evidence,
    PassageView,
    RetrievalOutcome,
    RetrievalReport,
)
from rag.domain.metrics import score_retrieval
from rag.domain.search_types import Passage


def question(name: str = "q1", *evidence: tuple[str, str], **changes: object) -> EvalQuestion:
    pairs = evidence or (("a.md", "the answer"),)
    fields: dict[str, object] = {
        "id": name, "question": f"{name}?", "kind": "limit", "product": "kafka",
        "answerable": True, "key_facts": ["fact"], "author": "test",
        "evidence": [Evidence(uri=uri, quote=quote) for uri, quote in pairs],
    }  # fmt: skip
    return EvalQuestion.model_validate(fields | changes)


def passage(uri: str, text: str, rank: int = 1, similarity: float = 0.5) -> Passage:
    return Passage(
        chunk_id=uuid4(), source_uri=uri, public_url=None, heading_path=("T",), content=text,
        char_start=0, char_end=len(text), similarity=similarity, rank=rank, score=0.1, ranks={},
    )  # fmt: skip


def outcome(
    name: str, found: int | None, page: int | None = None, *, answerable: bool = True,
    kind: str = "limit",
) -> RetrievalOutcome:  # fmt: skip
    return RetrievalOutcome(
        question=question(name, answerable=answerable, kind=kind), found_at=found,
        page_at=page or found, weak_match=False, best_similarity=0.5, ms=20,
        passages=(PassageView(source="b.md", headings=("B",), similarity=0.4, text="other"),),
    )  # fmt: skip


def report(
    outcomes: Sequence[RetrievalOutcome], *, commit: str = "abc1234", name: str = "golden",
    label: str = "", minute: int = 0,
) -> RetrievalReport:  # fmt: skip
    return RetrievalReport(
        set_name=name, commit=commit, label=label, config={"reranker": "none"},
        created_at=datetime(2026, 1, 1, 12, minute, tzinfo=UTC),
        scores=score_retrieval(outcomes), outcomes=tuple(outcomes),
    )  # fmt: skip
