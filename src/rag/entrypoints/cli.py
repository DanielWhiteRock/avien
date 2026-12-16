"""The `rag` command."""

import argparse
import sys
from collections.abc import Callable, Sequence

import psycopg

from rag.entrypoints.settings import Settings
from rag.infrastructure.embedding.onnx import OnnxEmbedder
from rag.infrastructure.logging import configure_logging
from rag.infrastructure.postgres.migrate import migrate

UNREACHABLE = "Database unavailable. Is the stack running? Try: docker compose up -d"


def run_migrate(settings: Settings, _: argparse.Namespace) -> int:
    migrate(settings.database_url)
    print("schema up to date")
    return 0


def run_health(settings: Settings, _: argparse.Namespace) -> int:
    with psycopg.connect(settings.database_url, connect_timeout=3) as conn:
        conn.execute("select 1 from sources limit 1")
    print("database ok")
    return 0


def run_embed_check(settings: Settings, _: argparse.Namespace) -> int:
    vector = OnnxEmbedder(settings.model_dir, settings.embed_threads).embed_query("ready?")
    print(f"{len(vector)} dimensions, ok")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rag", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    def add(name: str, run: Callable[[Settings, argparse.Namespace], int], text: str) -> None:
        commands.add_parser(name, help=text).set_defaults(run=run)

    add("migrate", run_migrate, "create or update the database schema")
    add("health", run_health, "check the database")
    add("embed-check", run_embed_check, "load the embedding model and embed one sentence")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = Settings()
    configure_logging(args.command, settings.log_dir)
    try:
        return int(args.run(settings, args))
    except psycopg.OperationalError:
        print(UNREACHABLE, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
