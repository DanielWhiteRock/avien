"""Does the judge notice wrong answers? Has answers judged that are wrong in a known way.

python scripts/check_judge.py eval_reports/<answers report>.json scripts/spoiled_answers.json
"""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from rag.domain.answer_types import AnswerReport, score_verdict
from rag.infrastructure.claude_cli.judge import ClaudeCliAnswerJudge
from rag.infrastructure.claude_cli.runner import ClaudeRunner


def main() -> int:
    report = AnswerReport.model_validate_json(Path(sys.argv[1]).read_text())
    outcomes = {outcome.question.id: outcome for outcome in report.outcomes}
    judge = ClaudeCliAnswerJudge(ClaudeRunner(), "claude-opus-5-5")

    def check(case: dict[str, str]) -> tuple[dict[str, str], float]:
        outcome = outcomes[case["id"]]
        assert outcome.answer is not None
        text = outcome.answer.text
        if "add" in case:
            text += "\n\n" + case["add"]
        else:
            text = case["answer"]
        verdict = judge.judge(outcome.question, outcome.answer.model_copy(update={"text": text}))
        return case, score_verdict(outcome.question, verdict)

    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(check, json.loads(Path(sys.argv[2]).read_text())))
    noticed = sum(score < report.config["correct_from"] for _, score in results)  # type: ignore[operator]
    for case, score in results:
        print(f"{score:.2f}  {case['id']}  {case['how']}")
    print(f"{noticed} of {len(results)} wrong answers noticed")
    return 0 if noticed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
