import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from rag.entrypoints.cli import build_parser
from rag.entrypoints.wiring import Container
from rag.infrastructure.reports.files import ReportFiles
from tests.unit.evaluation.samples import outcome, passage, question, report
from tests.unit.evaluation.test_retrieval import Search


def run(arguments: list[str], search: Any = None) -> int:
    args = build_parser().parse_args(arguments)
    return int(args.run(cast(Container, SimpleNamespace(search=search)), args))


@pytest.fixture
def golden(tmp_path: Path) -> Path:
    path = tmp_path / "golden.jsonl"
    path.write_text(question("q1").model_dump_json() + "\n" + question("q2").model_dump_json())
    return path


@pytest.mark.parametrize(("threshold", "code"), [(0.5, 0), (0.6, 1)])
def test_eval_fails_below_the_threshold_but_keeps_the_report(
    golden: Path, tmp_path: Path, threshold: float, code: int
) -> None:
    limits = tmp_path / "thresholds.json"
    limits.write_text(json.dumps({"golden": {"evidence@8": threshold}}))
    search = Search({"q1?": [passage("a.md", "the answer")]})
    out = tmp_path / "out"
    arguments = ["eval", str(golden), "--out", str(out), "--commit", "abc"]
    assert run([*arguments, "--thresholds", str(limits)], search) == code
    (saved,) = ReportFiles(out).retrieval()
    assert (saved.set_name, saved.commit) == ("golden", "abc")


def test_compare_prints_what_changed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    files = ReportFiles(tmp_path)
    before = files.save(report([outcome("a", None), outcome("b", 1)], commit="one"))
    after = files.save(report([outcome("a", 1), outcome("b", None)], commit="two"))
    assert run(["eval-compare", str(before), str(after)]) == 0
    printed = capsys.readouterr().out
    assert "won: a" in printed
    assert "lost: b" in printed


def test_summary_is_written_next_to_the_reports(tmp_path: Path) -> None:
    ReportFiles(tmp_path).save(report([outcome("a", 1)]))
    assert run(["eval-summary", str(tmp_path)]) == 0
    assert "# Evaluation results" in (tmp_path / "SUMMARY.md").read_text()
