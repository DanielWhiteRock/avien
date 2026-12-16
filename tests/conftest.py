"""Shared fixtures: one migrated Postgres per test session, emptied before each test."""

import os
from collections.abc import Iterator

import psycopg
import pytest

# Docker Desktop reports its socket by a Mac path that containers cannot mount.
os.environ.setdefault("TESTCONTAINERS_DOCKER_SOCKET_OVERRIDE", "/var/run/docker.sock")

from testcontainers.community.postgres import PostgresContainer

from rag.infrastructure.postgres.migrate import migrate

IMAGE = "pgvector/pgvector:pg16"


@pytest.fixture(scope="session")
def migrated_url() -> Iterator[str]:
    with PostgresContainer(IMAGE, driver=None) as container:
        url = container.get_connection_url()
        migrate(url)
        yield url


@pytest.fixture
def database_url(migrated_url: str) -> str:
    with psycopg.connect(migrated_url, autocommit=True) as conn:
        conn.execute("truncate sources, ingest_runs, searches, index_meta cascade")
    return migrated_url


@pytest.fixture
def db(database_url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(database_url, autocommit=True) as conn:
        yield conn
