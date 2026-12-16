from pathlib import Path

import pytest

from rag.infrastructure.embedding.token_counter import BgeTokenCounter


@pytest.fixture(scope="module")
def counter(model_dir: Path) -> BgeTokenCounter:
    return BgeTokenCounter(model_dir / "tokenizer.json")


@pytest.mark.parametrize(
    ("text", "tokens"), [("", 0), ("hello world", 2), ("max_connections", 3), ("=====", 5)]
)
def test_counts_like_the_model_without_its_two_markers(
    counter: BgeTokenCounter, text: str, tokens: int
) -> None:
    assert counter.count(text) == tokens


def test_long_text_is_counted_in_full(counter: BgeTokenCounter) -> None:
    assert counter.count("word " * 2000) == 2000
