import os

import pytest

from rag.entrypoints.settings import Settings


@pytest.fixture(autouse=True)
def empty_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in list(os.environ):
        monkeypatch.delenv(name)


def test_settings_need_no_environment() -> None:
    settings = Settings()
    assert settings.search_top_k == 8
    assert settings.search_candidates == 50
    assert settings.max_document_bytes == 10_485_760


def test_environment_overrides_a_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EMBED_THREADS", "2")
    assert Settings().embed_threads == 2


@pytest.mark.parametrize("value", ["0", "21", "many"])
def test_top_k_outside_the_tool_range_is_refused(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("SEARCH_TOP_K", value)
    with pytest.raises(ValueError, match="search_top_k"):
        Settings()
