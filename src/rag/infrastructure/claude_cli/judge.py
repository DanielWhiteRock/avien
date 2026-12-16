"""A stronger model checks the answer against the facts and the passages."""

import json
from importlib.resources import files

from pydantic import BaseModel, ValidationError

from rag.domain.answer_types import Answer, Finding, State, Verdict
from rag.domain.errors import RagError
from rag.domain.eval_types import EvalQuestion
from rag.infrastructure.claude_cli.runner import ClaudeRunner, result_of

PROMPT = "judge_v1"


class _Rated(BaseModel):
    fact: int
    state: State
    why: str


class _Reply(BaseModel):
    facts: list[_Rated]
    unsupported: list[str]
    declined: bool


# Written out, because the command accepts neither references nor titles in a schema.
_SCHEMA = {
    "type": "object",
    "properties": {
        "facts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "fact": {"type": "integer"},
                    "state": {"type": "string", "enum": ["stated", "missing", "contradicted"]},
                    "why": {"type": "string"},
                },
                "required": ["fact", "state", "why"],
            },
        },
        "unsupported": {"type": "array", "items": {"type": "string"}},
        "declined": {"type": "boolean"},
    },
    "required": ["facts", "unsupported", "declined"],
}


class ClaudeCliAnswerJudge:
    def __init__(self, runner: ClaudeRunner, model: str) -> None:
        self._runner = runner
        self._model = model
        self._rules = files("rag.prompts").joinpath(f"{PROMPT}.md").read_text(encoding="utf-8")

    @property
    def name(self) -> str:
        return f"{self._model}, {PROMPT}"

    def judge(self, question: EvalQuestion, answer: Answer) -> Verdict:
        material = {
            "question": question.question,
            "facts": dict(enumerate(question.key_facts, start=1)),
            "evidence": [one.model_dump() for one in question.evidence],
            "passages": [one.model_dump() for one in dict.fromkeys(answer.seen)],
            "answer": answer.text,
        }
        events = self._runner.session(
            f"{self._rules}\n{json.dumps(material, ensure_ascii=False, indent=1)}",
            ["--model", self._model, "--json-schema", json.dumps(_SCHEMA)],
        )
        try:
            reply = _Reply.model_validate(result_of(events).get("structured_output"))
            facts = {one.fact: one for one in reply.facts}
            return Verdict(
                facts=tuple(
                    Finding(fact=text, state=facts[number].state, why=facts[number].why)
                    for number, text in enumerate(question.key_facts, start=1)
                ),
                unsupported=tuple(reply.unsupported),
                declined=reply.declined,
            )
        except (ValidationError, KeyError) as error:
            raise RagError(f"the judge's reply is not usable: {error}") from error
