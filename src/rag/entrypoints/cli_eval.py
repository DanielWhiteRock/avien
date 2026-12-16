"""Commands to measure the search with questions whose answers are known."""

import argparse
import json
from collections.abc import Callable
from pathlib import Path

from rag.application.evaluation.retrieval import RunRetrievalEval
from rag.domain.metrics import compare
from rag.entrypoints.wiring import Container
from rag.infrastructure.reports.files import ReportFiles, load_questions
from rag.infrastructure.reports.summary import render_summary

type Command = Callable[[Container, argparse.Namespace], int]


def run_eval(container: Container, args: argparse.Namespace) -> int:
    name = args.questions.stem
    questions = load_questions(args.questions)
    runner = RunRetrievalEval(container.search)
    report = runner.run(name, questions, commit=args.commit, label=args.label)
    path = ReportFiles(args.out).save(report)
    for metric, score in report.scores.items():
        print(f"{metric:11} {score.value:.2f}  ({score.low:.2f} to {score.high:.2f})")
    print(f"report: {path}")
    if args.thresholds is None:
        return 0
    limits = json.loads(args.thresholds.read_text()).get(name, {})
    failed = {key: limit for key, limit in limits.items() if report.scores[key].value < limit}
    for metric, limit in failed.items():
        print(f"{metric} is below {limit}")
    return 1 if failed else 0


def run_compare(_: Container, args: argparse.Namespace) -> int:
    files = ReportFiles(args.before.parent)
    before, after = files.load(args.before), files.load(args.after)
    for metric, score in after.scores.items():
        print(f"{metric:11} {before.scores[metric].value:.2f} -> {score.value:.2f}")
    result = compare(before.outcomes, after.outcomes)
    print(f"won: {', '.join(result.won) or 'none'}")
    print(f"lost: {', '.join(result.lost) or 'none'}")
    return 0


def run_summary(_: Container, args: argparse.Namespace) -> int:
    path = args.folder / "SUMMARY.md"
    path.write_text(render_summary(ReportFiles(args.folder).retrieval()), encoding="utf-8")
    print(path)
    return 0


def add_eval_commands(add: Callable[[str, Command, str], argparse.ArgumentParser]) -> None:
    evaluate = add("eval", run_eval, "ask every question of a file and score the search")
    evaluate.add_argument("questions", type=Path, help="for example evals/golden.jsonl")
    evaluate.add_argument("--out", type=Path, default=Path("eval_reports"))
    evaluate.add_argument("--commit", default="unknown")
    evaluate.add_argument("--label", default="")
    evaluate.add_argument("--thresholds", type=Path, help="exit 1 if a score is below its limit")
    compare_two = add("eval-compare", run_compare, "show which questions a change won and lost")
    compare_two.add_argument("before", type=Path)
    compare_two.add_argument("after", type=Path)
    add("eval-summary", run_summary, "write SUMMARY.md from all reports").add_argument(
        "folder", type=Path, nargs="?", default=Path("eval_reports")
    )
