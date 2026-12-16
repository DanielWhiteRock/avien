"""Commands to measure the search with questions whose answers are known."""

import argparse
import json
from collections.abc import Callable
from pathlib import Path

from rag.application.evaluation.answers import RunAnswerEval
from rag.application.evaluation.retrieval import RunRetrievalEval
from rag.domain.answer_types import AnswerReport
from rag.domain.metrics import compare
from rag.entrypoints.wiring import Container
from rag.infrastructure.claude_cli.engine import ClaudeCodeAnswerEngine
from rag.infrastructure.claude_cli.judge import ClaudeCliAnswerJudge
from rag.infrastructure.claude_cli.runner import ClaudeRunner
from rag.infrastructure.reports.files import AnswerProgress, ReportFiles, load_questions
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
    files = ReportFiles(args.folder)
    path.write_text(render_summary(files.retrieval(), files.answers()), encoding="utf-8")
    print(path)
    return 0


def run_answers(container: Container, args: argparse.Namespace) -> int:
    name = args.questions.stem
    runner = ClaudeRunner()
    evaluation = RunAnswerEval(
        ClaudeCodeAnswerEngine(runner, args.engine, args.mcp_config),
        ClaudeCliAnswerJudge(runner, args.judge),
        correct_from=container.settings.judge_correct_from,
        workers=args.workers,
    )
    progress = AnswerProgress(args.out / f".progress-{name}-{args.commit}.jsonl")
    if not args.resume:
        progress.clear()
    report = evaluation.run(
        name, load_questions(args.questions)[: args.limit], commit=args.commit, label=args.label,
        done=progress.finished(), save=progress.add,
    )  # fmt: skip
    print_answers(report)
    if report.failed:
        print(f"{report.failed} failed; run again with --resume")
        return 1
    print(f"report: {ReportFiles(args.out).save_answers(report)}")
    progress.clear()
    return 0


def print_answers(report: AnswerReport) -> None:
    for outcome in report.outcomes:
        score = "fail" if outcome.score is None else f"{outcome.score:.2f}"
        seen = "" if outcome.evidence_seen or not outcome.question.answerable else "  NOT SEEN"
        print(f"{score}  {outcome.question.id}  {outcome.question.question}{seen}")
        if outcome.failure:
            print(f"      {outcome.failure}")
        for finding in outcome.verdict.facts if outcome.verdict else ():
            if finding.state != "stated":
                print(f"      {finding.state}: {finding.fact} ({finding.why})")
        for claim in outcome.verdict.unsupported if outcome.verdict else ():
            print(f"      unsupported: {claim}")
    answers = [outcome.answer for outcome in report.outcomes if outcome.answer]
    used = max((answer.plan_used or 0 for answer in answers), default=0)
    print(
        f"mean score {report.mean_score:.2f}, correct {report.correct.value:.2f}; "
        f"{sum(one.input_tokens for one in answers)} tokens read, "
        f"{sum(one.output_tokens for one in answers)} written; 5-hour limit at {used:.0%}"
    )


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
    answers = add("eval-answers", run_answers, "let Claude answer, and a judge score the answers")
    answers.add_argument("questions", type=Path)
    answers.add_argument("--out", type=Path, default=Path("eval_reports"))
    answers.add_argument("--commit", default="unknown")
    answers.add_argument("--label", default="")
    answers.add_argument("--limit", type=int)
    answers.add_argument("--resume", action="store_true", help="keep answers of a stopped run")
    answers.add_argument("--workers", type=int, default=3)
    answers.add_argument("--engine", default="claude-sonnet-5-5")
    answers.add_argument("--judge", default="claude-opus-5-5")
    answers.add_argument("--mcp-config", type=Path, default=Path(".mcp.json"))
