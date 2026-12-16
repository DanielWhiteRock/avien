from datetime import UTC, datetime
from pathlib import Path

import pytest

from rag.domain.answer_types import AnswerOutcome, AnswerReport, Finding, Verdict
from rag.domain.errors import RagError
from rag.domain.metrics import share_score
from rag.infrastructure.reports.files import ReportFiles, load_questions
from rag.infrastructure.reports.summary import render_summary
from tests.unit.evaluation.samples import outcome, question, report


def test_report_round_trip_and_name(tmp_path: Path) -> None:
    saved = report([outcome("a", 1)], commit="abc1234")
    path = ReportFiles(tmp_path).save(saved)
    assert path.name == "20260101T120000Z-abc1234-retrieval-golden.json"
    assert ReportFiles(tmp_path).load(path) == saved


def test_reports_are_listed_by_time(tmp_path: Path) -> None:
    files = ReportFiles(tmp_path)
    for minute in (5, 1, 3):
        files.save(report([outcome("a", 1)], minute=minute))
    assert [item.created_at.minute for item in files.retrieval()] == [1, 3, 5]


def test_questions_are_read_line_by_line(tmp_path: Path) -> None:
    path = tmp_path / "golden.jsonl"
    path.write_text(question("a").model_dump_json() + "\n\n" + question("b").model_dump_json())
    assert [item.id for item in load_questions(path)] == ["a", "b"]


def test_broken_question_names_its_line(tmp_path: Path) -> None:
    path = tmp_path / "golden.jsonl"
    path.write_text(question("a").model_dump_json() + '\n{"id": "b"}\n')
    with pytest.raises(RagError, match=r"golden\.jsonl, line 2"):
        load_questions(path)


def test_summary_shows_scores_misses_and_history() -> None:
    old = report([outcome("a", None), outcome("b", 1)], commit="old1111")
    new = report(
        [outcome("a", 2), outcome("b", 1), outcome("c", None, kind="how_to")],
        commit="new2222", minute=9, label="hybrid",
    )  # fmt: skip
    text = render_summary([old, new])
    assert "0.67" in text
    assert "| how_to | 0 of 1 |" in text
    assert "### c: c?" in text
    assert "the answer" in text  # the expected quote
    assert "b.md" in text  # what came back instead
    assert text.index("new2222") < text.index("old1111")
    assert "hybrid" in text


def test_held_out_first_pass_is_never_replaced_by_a_later_run() -> None:
    golden = report([outcome("a", 1)])
    first = report([outcome("h", None)], name="heldout", label="first_pass", minute=1)
    later = report([outcome("h", 1)], name="heldout", label="after_fix", minute=2)
    text = render_summary([golden, first, later])
    assert "Held-out, first pass: evidence@8 **0.00**" in text
    assert "Difference to golden: 1.00, more than 0.10" in text


def test_summary_without_reports() -> None:
    assert "No evaluation has been run" in render_summary([])


def test_summary_lists_answer_runs_and_every_answer_that_lost_points() -> None:
    good = AnswerOutcome(question=question("good"), score=1, correct=True)
    finding = Finding(fact="the port", state="missing", why="only the host")
    verdict = Verdict(facts=(finding,), unsupported=("It is free",), declined=False)
    bad = AnswerOutcome(question=question("bad"), score=0.5, verdict=verdict)
    answers = AnswerReport(
        set_name="group-1", commit="abc", created_at=datetime(2026, 12, 16, tzinfo=UTC), config={},
        mean_score=0.75, correct=share_score(1, 2), failed=0, outcomes=(good, bad),
    )  # fmt: skip
    text = render_summary([report([outcome("a", 1)])], [answers])
    assert "| 2026-12-16 00:00 | `abc` | group-1 |  | 0.75 | 1 of 2 |" in text
    assert "### bad: bad?" in text
    assert "missing: the port" in text
    assert "not supported: It is free" in text
    assert "### good" not in text
