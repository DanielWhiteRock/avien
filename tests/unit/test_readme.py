"""The README and its extended page are what reviewers follow, so what they name has to exist."""

import json
import re
from pathlib import Path

import pytest

from rag.entrypoints.cli import build_parser

ROOT = Path(__file__).parents[2]
README = (ROOT / "README.md").read_text()
BOTH = README + (ROOT / "readme_extended.md").read_text()
PAGES = ("README.md", "readme_extended.md", "docs/assumptions_limitions.md")


def test_claude_code_snippet_is_the_file_in_the_repository() -> None:
    snippets = [json.loads(block) for block in re.findall(r"```json\n(.*?)```", README, re.DOTALL)]
    assert json.loads((ROOT / ".mcp.json").read_text()) in snippets


def test_rag_commands_exist() -> None:
    choices = set(re.findall(r"[{,]([a-z-]+)(?=[,}])", build_parser().format_usage()))
    named = set(re.findall(r"(?<![-\w])rag ([a-z][a-z-]+)", BOTH))
    assert named
    assert named <= choices


def test_make_targets_exist() -> None:
    targets = set(re.findall(r"^([a-z-]+):", (ROOT / "Makefile").read_text(), re.MULTILINE))
    named = set(re.findall(r"(?:^|`)make ([a-z-]+)", BOTH, re.MULTILINE))
    assert named
    assert named <= targets


def test_every_setting_of_the_stack_is_explained() -> None:
    compose = (ROOT / "docker-compose.yml").read_text()
    settings = set(re.findall(r"\$\{([A-Z_]+):-", compose)) - {"PWD"}
    assert settings
    missing = {name for name in settings if f"`{name}`" not in BOTH}
    assert not missing


@pytest.mark.parametrize("page", PAGES)
def test_linked_files_exist(page: str) -> None:
    path = ROOT / page
    links = re.findall(r"\]\((?!http|#)([^)#]+)", path.read_text())
    assert links
    assert [link for link in links if not (path.parent / link).exists()] == []
