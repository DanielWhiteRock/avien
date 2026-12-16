"""Claude Code with our MCP server, as a reviewer uses it."""

import json
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

from rag.domain.answer_types import Answer, SeenPassage
from rag.domain.errors import RagError
from rag.infrastructure.claude_cli.runner import ClaudeRunner, result_of, tokens_of

SERVER = "aiven-rag"
_READING = ",".join(f"mcp__{SERVER}__{tool}" for tool in ("search", "get_source", "list_sources"))


def _blocks(events: Sequence[dict[str, Any]], role: str, kind: str) -> Iterator[dict[str, Any]]:
    for event in events:
        if event.get("type") != role:
            continue
        content = event["message"]["content"]
        if isinstance(content, list):
            yield from (block for block in content if block.get("type") == kind)


def _passages(content: Any) -> Iterator[SeenPassage]:
    texts = [content] if isinstance(content, str) else [part.get("text", "") for part in content]
    for text in texts:
        try:
            reply = json.loads(text)
        except json.JSONDecodeError:
            yield SeenPassage(source="", text=text)  # a tool error
            continue
        if "passages" in reply:
            for one in reply["passages"]:
                yield SeenPassage(
                    source=one["source"], headings=tuple(one["headings"]), text=one["text"]
                )
        else:
            yield SeenPassage(source=reply.get("uri", ""), text=reply.get("text") or text)


def _plan_used(events: Sequence[dict[str, Any]]) -> float | None:
    for event in reversed(events):
        windows = (event.get("rate_limit_info") or {}).get("unifiedWindows") or {}
        if "five_hour" in windows:
            return float(windows["five_hour"]["utilization"])
    return None


class ClaudeCodeAnswerEngine:
    def __init__(self, runner: ClaudeRunner, model: str, mcp_config: Path) -> None:
        self._runner = runner
        self.name = model
        self._mcp_config = mcp_config

    def answer(self, text: str) -> Answer:
        events = self._runner.session(
            text,
            ["--model", self.name, "--mcp-config", str(self._mcp_config.resolve()),
             "--allowedTools", _READING],
        )  # fmt: skip
        servers = {
            server["name"]: server["status"]
            for event in events
            for server in event.get("mcp_servers") or ()
        }
        if servers.get(SERVER) != "connected":
            raise RagError(f"the MCP server is not connected: {servers.get(SERVER)}")
        result = result_of(events)
        read, written = tokens_of(result)
        used = _blocks(events, "assistant", "tool_use")
        return Answer(
            text=str(result.get("result") or ""),
            searches=tuple(str(one["input"]["query"]) for one in used if "query" in one["input"]),
            seen=tuple(
                passage
                for block in _blocks(events, "user", "tool_result")
                for passage in _passages(block["content"])
            ),
            ms=int(result.get("duration_ms") or 0),
            input_tokens=read,
            output_tokens=written,
            plan_used=_plan_used(events),
        )
