"""Connections to Postgres, with one clear error when it cannot be reached."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Self

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout

from rag.domain.errors import DatabaseUnavailable

type Row = dict[str, Any]
type Connection = psycopg.Connection[Row]

_HELP = "The database cannot be reached. Start the stack with: docker compose up -d"
_NOT_READY = "The database is empty. Setup has not finished; see: docker compose logs setup"

# The pool logs every failed attempt by itself; the error we raise says it once.
logging.getLogger("psycopg.pool").setLevel(logging.ERROR)


class Database:
    """Opens connections when they are first needed and replaces broken ones."""

    def __init__(self, url: str, timeout: float = 5, max_size: int = 4) -> None:
        self._pool: ConnectionPool[Connection] = ConnectionPool(
            url,
            min_size=0,
            max_size=max_size,
            timeout=timeout,
            open=False,
            kwargs={"row_factory": dict_row, "connect_timeout": 3},
            check=ConnectionPool.check_connection,
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._pool.close()

    @contextmanager
    def connection(self) -> Iterator[Connection]:
        """A connection inside one transaction: committed at the end, undone on an error."""
        try:
            self._pool.open()
            with self._pool.connection() as conn:
                yield conn
        except (PoolTimeout, psycopg.OperationalError) as error:
            raise DatabaseUnavailable(_HELP) from error
        except psycopg.errors.UndefinedTable as error:
            raise DatabaseUnavailable(_NOT_READY) from error


def vector_literal(vector: tuple[float, ...]) -> str:
    """The text form pgvector reads."""
    return "[" + ",".join(f"{x:.8g}" for x in vector) + "]"
