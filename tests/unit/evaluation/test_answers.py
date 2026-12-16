from collections.abc import Sequence
from pathlib import Path

import pytest

from rag.application.evaluation.answers import RunAnswerEval
from rag.domain.answer_types import Answer, AnswerOutcome, Finding, SeenPassage, Verdict
from rag.domain.errors import RagError
from rag.domain.eval_types import EvalQuestion
from rag.infrastructure.reports.files import AnswerProgress, ReportFiles
from tests.unit.evaluation.samples import question


class Engine:
    name = "engine"

    def __init__(self, broken: Sequence[str] = ()) -> None:
        self.broken = broken
        self.asked: list[str] = []

    def answer(self, text: str) -> Answer:
        self.asked.append(text)
        if text in self.broken:
            raise RagError("timed out")
        seen = (SeenPassage(source="a.md", text="so the\nanswer is"),)
        return Answer(text=text, searches=("s",), seen=seen, ms=1, input_tokens=2, output_tokens=3)


class Judge:
    name = "judge"

    def judge(self, asked: EvalQuestion, answer: Answer) -> Verdict:
        finding = Finding(fact="fact", state="missing" if asked.id == "wrong" else "stated", why="")
        return Verdict(facts=(finding,), unsupported=(), declined=False)


def run(engine: Engine, *names: str, done: Sequence[AnswerOutcome] = ()) -> list[AnswerOutcome]:
    saved: list[AnswerOutcome] = []
    evaluation = RunAnswerEval(engine, Judge(), correct_from=0.9, workers=2)
    questions = [question(name) for name in names]
    report = evaluation.run("golden", questions, commit="c", done=done, save=saved.append)
    assert len(saved) == len(names) - len(done)
    assert report.config["engine"] == "engine"
    return list(report.outcomes)


def test_right_wrong_and_failed_answers() -> None:
    right, wrong, failed = run(Engine(broken=["late?"]), "right", "wrong", "late")
    assert (right.score, right.correct, right.evidence_seen) == (1, True, True)
    assert (wrong.score, wrong.correct) == (0, False)
    assert (failed.score, failed.correct, failed.failure) == (None, False, "timed out")


def test_finished_questions_are_not_asked_again() -> None:
    done = run(Engine(), "a")
    engine = Engine()
    assert [one.question.id for one in run(engine, "a", "b", done=done)] == ["a", "b"]
    assert engine.asked == ["b?"]


def test_report_scores() -> None:
    evaluation = RunAnswerEval(Engine(broken=["c?"]), Judge(), correct_from=0.9)
    report = evaluation.run("golden", [question("a"), question("wrong"), question("c")], commit="c")
    assert report.mean_score == pytest.approx(1 / 3)  # a failed answer counts as 0
    assert report.correct.value == pytest.approx(1 / 3)
    assert report.failed == 1


def test_progress_survives_a_stop_and_failures_are_retried(tmp_path: Path) -> None:
    outcomes = run(Engine(broken=["b?"]), "a", "b")
    progress = AnswerProgress(tmp_path / "p.jsonl")
    for outcome in outcomes:
        progress.add(outcome)
    assert [one.question.id for one in progress.finished()] == ["a"]


def test_report_file(tmp_path: Path) -> None:
    report = RunAnswerEval(Engine(), Judge(), correct_from=0.9).run(
        "g1", [question("a")], commit="c"
    )
    path = ReportFiles(tmp_path).save_answers(report)
    assert path.name.endswith("-c-answers-g1.json")
    assert ReportFiles(tmp_path).answers() == [report]
    assert ReportFiles(tmp_path).retrieval() == []
