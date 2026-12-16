"""Run the `claude` command without a terminal. It uses the login of whoever runs it."""

import json
import subprocess
import tempfile
from collections.abc import Sequence
from typing import Any

from rag.domain.errors import RagError

_ALWAYS = (
    "--print", "--verbose", "--output-format", "stream-json", "--no-session-persistence",
    "--setting-sources", "", "--strict-mcp-config", "--tools", "",
)  # fmt: skip


class ClaudeRunner:
    def __init__(self, command: str = "claude", timeout_s: int = 240) -> None:
        self._command = command
        self._timeout_s = timeout_s

    def run(self, prompt: str, arguments: Sequence[str]) -> list[dict[str, Any]]:
        """Every event of one session. Fails unless the session ended well."""
        try:
            # An empty folder: nothing from this project may reach the session.
            with tempfile.TemporaryDirectory() as folder:
                done = subprocess.run(
                    [self._command, *arguments],
                    input=prompt,
                    capture_output=True,
                    text=True,
                    timeout=self._timeout_s,
                    cwd=folder,
                    check=False,
                )
        except subprocess.TimeoutExpired as error:
            raise RagError(f"claude did not answer within {self._timeout_s} seconds") from error
        except FileNotFoundError as error:
            raise RagError("Claude Code is not installed: there is no `claude` command") from error
        events = []
        for line in done.stdout.splitlines():
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        failed = next((one for one in events if one.get("is_error")), None)
        if failed:
            raise RagError(f"claude failed: {failed.get('result') or failed.get('subtype')}")
        if done.returncode or not events:
            raise RagError(f"claude failed with exit code {done.returncode}: {done.stderr[-300:]}")
        return events

    def session(self, prompt: str, arguments: Sequence[str]) -> list[dict[str, Any]]:
        return self.run(prompt, [*_ALWAYS, *arguments])


def result_of(events: Sequence[dict[str, Any]]) -> dict[str, Any]:
    for event in events:
        if event.get("type") == "result":
            return event
    raise RagError("claude ended without a result")


def tokens_of(result: dict[str, Any]) -> tuple[int, int]:
    usage = result.get("usage") or {}
    read = sum(int(usage.get(name) or 0) for name in (
        "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens",
    ))  # fmt: skip
    return read, int(usage.get("output_tokens") or 0)
