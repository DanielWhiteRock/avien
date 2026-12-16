"""bge-small-en-v1.5 on ONNX Runtime: no PyTorch, no network, CPU only."""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from threading import Lock
from typing import Any

import numpy as np
import onnxruntime
from tokenizers import CompiledTokenizer, Tokenizer, Truncation

from rag.domain.types import EmbeddingModel, Vector

BGE_SMALL = EmbeddingModel(
    name="BAAI/bge-small-en-v1.5",
    revision="5c38ec7c405ec4b44b94cc5a9bb96e735b38267a",
    dimension=384,
)
_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
_MAX_TOKENS = 512
_BATCH = 8


@dataclass(frozen=True)
class _Loaded:
    session: Any
    tokenizer: CompiledTokenizer


class OnnxEmbedder:
    model = BGE_SMALL

    def __init__(self, model_dir: Path, threads: int) -> None:
        self._dir = model_dir
        self._threads = threads
        self._lock = Lock()

    def warm_up(self) -> None:
        """Load the model now instead of at the first use."""
        self.embed_query("warm up")

    def embed_query(self, text: str) -> Vector:
        return self.embed_passages([_QUERY_PREFIX + text])[0]

    def embed_passages(self, texts: Sequence[str]) -> list[Vector]:
        if not texts:
            return []
        loaded = self._load()
        encoded = loaded.tokenizer.encode_batch(
            list(texts), truncation=Truncation(_MAX_TOKENS), padding=None
        )
        ids = [encoding.ids for encoding in encoded]
        # Texts of similar length share a batch, so little time goes into padding.
        order = sorted(range(len(ids)), key=lambda index: len(ids[index]))
        vectors: dict[int, Vector] = {}
        for start in range(0, len(order), _BATCH):
            batch = order[start : start + _BATCH]
            for index, vector in zip(
                batch, self._run(loaded, [ids[i] for i in batch]), strict=True
            ):
                vectors[index] = tuple(vector.tolist())
        return [vectors[index] for index in range(len(ids))]

    def _run(self, loaded: _Loaded, ids: list[list[int]]) -> Any:
        width = max(len(row) for row in ids)
        tokens = np.zeros((len(ids), width), dtype=np.int64)
        mask = np.zeros_like(tokens)
        for index, row in enumerate(ids):
            tokens[index, : len(row)] = row
            mask[index, : len(row)] = 1
        (hidden,) = loaded.session.run(
            ["last_hidden_state"],
            {"input_ids": tokens, "attention_mask": mask, "token_type_ids": np.zeros_like(tokens)},
        )
        first = hidden[:, 0]  # this model puts the sentence's meaning in its first token
        return first / np.linalg.norm(first, axis=1, keepdims=True)

    def _load(self) -> _Loaded:
        with self._lock:
            return self._loaded

    @cached_property
    def _loaded(self) -> _Loaded:
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = self._threads
        # Threads must not spin while they wait: the server is idle most of the time.
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        session = onnxruntime.InferenceSession(
            str(self._dir / "model.onnx"), options, providers=["CPUExecutionProvider"]
        )
        tokenizer = Tokenizer.from_file(str(self._dir / "tokenizer.json")).compile()
        return _Loaded(session, tokenizer)
