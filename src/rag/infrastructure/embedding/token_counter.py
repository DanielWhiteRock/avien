"""Token counts from the embedding model's own tokenizer."""

from pathlib import Path

from tokenizers import Tokenizer


class BgeTokenCounter:
    def __init__(self, tokenizer_path: Path) -> None:
        self._tokenizer = Tokenizer.from_file(str(tokenizer_path)).compile()

    def count(self, text: str) -> int:
        """Tokens of the text itself, without the start and end markers."""
        encoding = self._tokenizer.encode(
            text, add_special_tokens=False, padding=None, truncation=None
        )
        return len(encoding.ids)
