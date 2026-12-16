"""Alembic entry point. The URL is passed in by `migrate()`, never read from a file."""

from alembic import context
from sqlalchemy import create_engine, pool


def sqlalchemy_url(url: str) -> str:
    return url.replace("postgresql://", "postgresql+psycopg://", 1)


engine = create_engine(
    sqlalchemy_url(context.config.attributes["database_url"]), poolclass=pool.NullPool
)
with engine.connect() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
