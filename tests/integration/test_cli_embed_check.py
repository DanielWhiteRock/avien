from pathlib import Path

import pytest

from rag.entrypoints.cli import main


def test_embed_check_runs_the_model(
    model_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    monkeypatch.setenv("MODEL_DIR", str(model_dir))
    monkeypatch.setenv("LOG_DIR", str(tmp_path))
    assert main(["embed-check"]) == 0
    assert capsys.readouterr().out == "768 dimensions, ok\n"
