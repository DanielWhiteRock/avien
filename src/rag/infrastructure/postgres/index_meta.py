"""One embedding model per index: distances between two models' vectors mean nothing."""

from rag.domain.errors import ModelMismatch
from rag.domain.types import EmbeddingModel
from rag.infrastructure.postgres.pool import Database


def ensure_model(database: Database, model: EmbeddingModel) -> None:
    """Record the model on first use; refuse any other one afterwards."""
    with database.connection() as conn:
        conn.execute(
            "insert into index_meta (embedding_model, embedding_revision, embedding_dimension) "
            "values (%s, %s, %s) on conflict do nothing",
            [model.name, model.revision, model.dimension],
        )
        row = conn.execute("select * from index_meta").fetchone()
    found = row and (row["embedding_model"], row["embedding_revision"])
    if found != (model.name, model.revision):
        raise ModelMismatch(
            f"The index was built with {found}, but the server uses {model.name} at "
            f"{model.revision}. Rebuild the index with: rag reindex"
        )


def clear_index(database: Database) -> None:
    """Forget every source and the model, so that the index can be built again."""
    with database.connection() as conn:
        conn.execute("truncate sources, ingest_runs, index_meta cascade")
