"""Download the embedding model at a pinned revision and verify it.

Standard library only: the Docker build runs it before any dependency or source is copied.
"""

import hashlib
import sys
import time
import urllib.request
from pathlib import Path

REPO = "BAAI/bge-small-en-v1.5"
REVISION = "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
FILES = {
    # name here: (name in the repository, SHA-256)
    "tokenizer.json": (
        "tokenizer.json",
        "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    ),
    "model.onnx": (
        "onnx/model.onnx",
        "828e1496d7fabb79cfa4dcd84fa38625c0d3d21da474a00f08db0f559940cf35",
    ),
}
ATTEMPTS = 4


def sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def fetch(remote: str, expected: str, target: Path) -> None:
    url = f"https://huggingface.co/{REPO}/resolve/{REVISION}/{remote}"
    part = target.with_suffix(".part")
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(url, timeout=60) as response, part.open("wb") as file:
                while block := response.read(1 << 20):
                    file.write(block)
            if (found := sha256(part)) != expected:
                raise OSError(f"checksum is {found}, expected {expected}")
            part.rename(target)
            return
        except OSError as error:
            print(f"{remote}: attempt {attempt} of {ATTEMPTS} failed: {error}", flush=True)
            time.sleep(2**attempt)
    sys.exit(f"Could not download {url}")


def main(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, (remote, expected) in FILES.items():
        target = folder / name
        if target.is_file() and sha256(target) == expected:
            print(f"{name}: already there", flush=True)
            continue
        fetch(remote, expected, target)
        print(f"{name}: {target.stat().st_size / 1e6:.0f} MB, checksum ok", flush=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
