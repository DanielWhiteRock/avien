"""Vectors already in the database: text that did not change is not embedded again."""

import json
from collections.abc import Sequence

from rag.domain.types import Vector
from rag.infrastructure.postgres.pool import Database


class DatabaseLookup:
    def __init__(self, database: Database) -> None:
        self._database = database

    def all_of(self, collection: str) -> dict[str, Vector]:
        """Every vector of a collection, to write a seed file from."""
        with self._database.connection() as conn:
            rows = conn.execute(
                "select distinct on (embed_sha256) embed_sha256, embedding::text as embedding "
                "from chunks c join sources s on s.id = c.source_id where s.collection = %s",
                [collection],
            ).fetchall()
        return {row["embed_sha256"]: tuple(json.loads(row["embedding"])) for row in rows}

    def find(self, hashes: Sequence[str]) -> dict[str, Vector]:
        if not hashes:
            return {}
        with self._database.connection() as conn:
            rows = conn.execute(
                "select distinct on (embed_sha256) embed_sha256, embedding::text as embedding "
                "from chunks where embed_sha256 = any(%s)",
                [list(hashes)],
            ).fetchall()
        return {row["embed_sha256"]: tuple(json.loads(row["embedding"])) for row in rows}
