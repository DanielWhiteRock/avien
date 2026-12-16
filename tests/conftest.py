"""Shared fixtures: one migrated Postgres per test session, emptied before each test."""

import os
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest

# Docker Desktop reports its socket by a Mac path that containers cannot mount.
os.environ.setdefault("TESTCONTAINERS_DOCKER_SOCKET_OVERRIDE", "/var/run/docker.sock")

from testcontainers.community.postgres import PostgresContainer

from rag.infrastructure.postgres.migrate import migrate
from rag.infrastructure.postgres.pool import Database

IMAGE = "pgvector/pgvector:pg16"


@pytest.fixture(scope="session")
def migrated_url() -> Iterator[str]:
    with PostgresContainer(IMAGE, driver=None) as container:
        url = container.get_connection_url()
        migrate(url)
        yield url


def empty(url: str) -> None:
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("truncate sources, ingest_runs, searches, index_meta cascade")


@pytest.fixture
def database_url(migrated_url: str) -> str:
    empty(migrated_url)
    return migrated_url


@pytest.fixture
def db(database_url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(database_url, autocommit=True) as conn:
        yield conn


@pytest.fixture
def database(database_url: str) -> Iterator[Database]:
    with Database(database_url) as database:
        yield database


@pytest.fixture(scope="session")
def model_dir() -> Path:
    """The real embedding model: `make test` downloads it once."""
    folder = Path(os.environ.get("MODEL_DIR", "models/bge-small-en-v1.5"))
    if not (folder / "model.onnx").is_file():
        pytest.skip("no local copy of the model; run `make models`")
    return folder
