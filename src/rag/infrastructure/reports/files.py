"""Question sets and reports, as files in the repository."""

from pathlib import Path

from pydantic import ValidationError

from rag.domain.answer_types import AnswerOutcome, AnswerReport
from rag.domain.errors import RagError
from rag.domain.eval_types import EvalQuestion, RetrievalReport


def load_questions(path: Path) -> list[EvalQuestion]:
    questions = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            questions.append(EvalQuestion.model_validate_json(line))
        except ValidationError as error:
            raise RagError(f"{path.name}, line {number}: {error}") from error
    return questions


class ReportFiles:
    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def save(self, report: RetrievalReport) -> Path:
        return self._write(report, "retrieval")

    def save_answers(self, report: AnswerReport) -> Path:
        return self._write(report, "answers")

    def _write(self, report: RetrievalReport | AnswerReport, kind: str) -> Path:
        self._folder.mkdir(parents=True, exist_ok=True)
        time = f"{report.created_at:%Y%m%dT%H%M%SZ}"
        path = self._folder / f"{time}-{report.commit}-{kind}-{report.set_name}.json"
        path.write_text(report.model_dump_json(indent=1) + "\n", encoding="utf-8")
        return path

    def load(self, path: Path) -> RetrievalReport:
        return RetrievalReport.model_validate_json(path.read_text(encoding="utf-8"))

    def retrieval(self) -> list[RetrievalReport]:
        """Every retrieval report, oldest first."""
        found = [self.load(path) for path in self._folder.glob("*-retrieval-*.json")]
        return sorted(found, key=lambda report: report.created_at)

    def answers(self) -> list[AnswerReport]:
        """Every answer report, oldest first."""
        found = [
            AnswerReport.model_validate_json(path.read_text(encoding="utf-8"))
            for path in self._folder.glob("*-answers-*.json")
        ]
        return sorted(found, key=lambda report: report.created_at)


class AnswerProgress:
    """Outcomes so far, one per line: a run that stops does not pay twice."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def add(self, outcome: AnswerOutcome) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a", encoding="utf-8") as file:
            file.write(outcome.model_dump_json() + "\n")

    def finished(self) -> list[AnswerOutcome]:
        """Without the failed ones, so that they are asked again."""
        if not self._path.is_file():
            return []
        lines = self._path.read_text(encoding="utf-8").splitlines()
        outcomes = [AnswerOutcome.model_validate_json(line) for line in lines]
        return [outcome for outcome in outcomes if outcome.failure is None]

    def clear(self) -> None:
        self._path.unlink(missing_ok=True)
