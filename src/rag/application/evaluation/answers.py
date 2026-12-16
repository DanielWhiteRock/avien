"""Let Claude answer every question of a set, and let a judge check the answers."""

from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Lock
from typing import Protocol

from rag.domain.answer_types import Answer, AnswerOutcome, AnswerReport, Verdict, score_verdict
from rag.domain.errors import RagError
from rag.domain.eval_types import EvalQuestion
from rag.domain.metrics import found_in, share_score


class AnswerEngine(Protocol):
    @property
    def name(self) -> str: ...

    def answer(self, text: str) -> Answer: ...


class AnswerJudge(Protocol):
    @property
    def name(self) -> str: ...

    def judge(self, question: EvalQuestion, answer: Answer) -> Verdict: ...


def _ignore(_: AnswerOutcome) -> None:
    return None


class RunAnswerEval:
    def __init__(
        self, engine: AnswerEngine, judge: AnswerJudge, correct_from: float, workers: int = 1
    ) -> None:
        self._engine = engine
        self._judge = judge
        self._correct_from = correct_from
        self._workers = workers

    def run(
        self,
        set_name: str,
        questions: Sequence[EvalQuestion],
        *,
        commit: str,
        label: str = "",
        done: Sequence[AnswerOutcome] = (),
        save: Callable[[AnswerOutcome], None] = _ignore,
    ) -> AnswerReport:
        known = {outcome.question.id: outcome for outcome in done}
        lock = Lock()

        def ask(question: EvalQuestion) -> AnswerOutcome:
            if question.id in known:
                return known[question.id]
            outcome = self._ask(question)
            with lock:
                save(outcome)
            return outcome

        with ThreadPoolExecutor(self._workers) as pool:
            outcomes = tuple(pool.map(ask, questions))
        return AnswerReport(
            set_name=set_name,
            commit=commit,
            label=label,
            created_at=datetime.now(UTC).replace(microsecond=0),
            config={
                "engine": self._engine.name,
                "judge": self._judge.name,
                "correct_from": self._correct_from,
            },
            mean_score=sum(one.score or 0 for one in outcomes) / max(1, len(outcomes)),
            correct=share_score(sum(one.correct for one in outcomes), len(outcomes)),
            failed=sum(one.failure is not None for one in outcomes),
            outcomes=outcomes,
        )

    def _ask(self, question: EvalQuestion) -> AnswerOutcome:
        answer = None
        try:
            answer = self._engine.answer(question.question)
            verdict = self._judge.judge(question, answer)
            score = score_verdict(question, verdict)
        except (RagError, ValueError) as error:
            return AnswerOutcome(question=question, answer=answer, failure=str(error))
        return AnswerOutcome(
            question=question,
            answer=answer,
            verdict=verdict,
            score=score,
            correct=score >= self._correct_from,
            evidence_seen=any(
                one.uri == passage.source and found_in(one.quote, passage.text)
                for one in question.evidence
                for passage in answer.seen
            ),
        )
