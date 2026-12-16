"""Question sets and reports, as files in the repository."""

from pathlib import Path

from pydantic import ValidationError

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
        self._folder.mkdir(parents=True, exist_ok=True)
        time = f"{report.created_at:%Y%m%dT%H%M%SZ}"
        path = self._folder / f"{time}-{report.commit}-retrieval-{report.set_name}.json"
        path.write_text(report.model_dump_json(indent=1) + "\n", encoding="utf-8")
        return path

    def load(self, path: Path) -> RetrievalReport:
        return RetrievalReport.model_validate_json(path.read_text(encoding="utf-8"))

    def retrieval(self) -> list[RetrievalReport]:
        """Every retrieval report, oldest first."""
        found = [self.load(path) for path in self._folder.glob("*-retrieval-*.json")]
        return sorted(found, key=lambda report: report.created_at)
