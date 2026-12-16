"""Vectors from the model authors' recommended library, to check our ONNX code against.

Run once, in a throwaway container:
  docker run --rm -v "$PWD:/w" -w /w python:3.12-slim sh -c \\
    "pip install -q torch --index-url https://download.pytorch.org/whl/cpu &&
     pip install -q sentence-transformers && python scripts/make_reference_vectors.py"
"""

import json
from pathlib import Path

from sentence_transformers import SentenceTransformer

QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
QUERIES = [
    "How many connections does a MySQL service allow?",
    "log.retention.ms",
    "Wie erstelle ich einen Kafka-Dienst?",
]
PASSAGES = [
    "Advanced parameters for Aiven for Apache Kafka® > ip_filter\n\nAllow incoming connections.",
    "max_connections = 75 x 2 + 1",
    "avn service create --service-type pg --plan startup-4",
    "word",
    "A longer passage about backups. " * 30,
    "Far too long for the model, so it is cut. " * 200,
    "日本語のテキスト and emoji 🚀",
]


def main() -> None:
    model = SentenceTransformer(
        "BAAI/bge-small-en-v1.5", revision="5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
    )

    def vectors(texts: list[str], prefix: str = "") -> list[dict[str, object]]:
        found = model.encode([prefix + text for text in texts], normalize_embeddings=True)
        return [
            {"text": text, "vector": [round(float(x), 7) for x in vector]}
            for text, vector in zip(texts, found, strict=True)
        ]

    data = {"queries": vectors(QUERIES, QUERY_PREFIX), "passages": vectors(PASSAGES)}
    Path("tests/fixtures/reference_vectors.json").write_text(
        json.dumps(data, ensure_ascii=False) + "\n"
    )


if __name__ == "__main__":
    main()
