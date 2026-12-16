"""The `rag` command."""

import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from pydantic import ValidationError

from rag.domain.errors import RagError
from rag.domain.ingest_types import (
    CompletenessReport,
    FileStatus,
    IngestOrigin,
    IngestSummary,
    IngestTarget,
)
from rag.entrypoints.cli_eval import add_eval_commands
from rag.entrypoints.cli_search import add_search_commands
from rag.entrypoints.settings import Settings
from rag.entrypoints.wiring import DOCS_COLLECTION, Container
from rag.infrastructure.embedding.seed_file import write_seed
from rag.infrastructure.logging import configure_logging
from rag.infrastructure.postgres.index_meta import clear_index
from rag.infrastructure.postgres.migrate import migrate
from rag.infrastructure.postgres.vector_lookup import DatabaseLookup

type Command = Callable[[Container, argparse.Namespace], int]


def print_summary(summary: IngestSummary) -> None:
    counts = ", ".join(f"{number} {status}" for status, number in summary.by_status.items())
    print(
        f"{counts}; {summary.chunks_written} chunks written, embeddings: "
        f"{summary.embeddings_reused} reused, {summary.embeddings_computed} computed"
    )
    for uri, reason in summary.failures.items():
        print(f"  failed: {uri}: {reason}")
    for uri in summary.removed:
        print(f"  removed: {uri}")


def print_report(report: CompletenessReport) -> None:
    done = sum(report.by_status.values()) - report.by_status.get(FileStatus.PENDING, 0)
    print(f"{done} of {report.files_scanned} files accounted for")
    for problem in report.problems:
        print(f"  problem: {problem}")
    print("complete" if report.complete else "NOT COMPLETE")


def check_docs(container: Container) -> CompletenessReport:
    """Compare the docs on disk with the checklist and with the stored chunks."""
    folder = str(container.settings.docs_dir)
    uris = container.files.open(IngestTarget(path=folder)).uris
    return container.ledger.completeness(folder, uris)


def run_migrate(container: Container, _: argparse.Namespace) -> int:
    migrate(container.settings.database_url)
    print("schema up to date")
    return 0


def run_health(container: Container, _: argparse.Namespace) -> int:
    container.browse.list(limit=1)
    print("database ok")
    return 0


def run_embed_check(container: Container, _: argparse.Namespace) -> int:
    vector = container.embedder.embed_query("ready?")
    print(f"{len(vector)} dimensions, ok")
    return 0


def run_setup(container: Container, args: argparse.Namespace) -> int:
    migrate(container.settings.database_url)
    lookups = [] if args.no_seed else [container.seed()]
    target = IngestTarget(path=str(container.settings.docs_dir))
    print_summary(container.ingest(lookups).run(target, IngestOrigin.SETUP))
    # An incomplete index is reported but still usable, so it does not stop the stack.
    print_report(check_docs(container))
    return 0


def run_reindex(container: Container, args: argparse.Namespace) -> int:
    if not args.yes:
        own = container.browse.list(limit=1).totals
        own.pop(DOCS_COLLECTION, None)
        print(
            "This deletes the index and builds it again from Aiven's docs. "
            f"Your own {sum(own.values())} sources have to be ingested again. "
            "Run it with --yes to go on."
        )
        return 1
    clear_index(container.database)
    return run_setup(container, args)


def run_verify(container: Container, _: argparse.Namespace) -> int:
    report = check_docs(container)
    print_report(report)
    return 0 if report.complete else 1


def run_ingest(container: Container, args: argparse.Namespace) -> int:
    is_url = args.target.startswith(("http://", "https://"))
    target = IngestTarget(url=args.target) if is_url else IngestTarget(path=args.target)
    summary = container.ingest().run(target, IngestOrigin.CLI)
    print_summary(summary)
    return 1 if summary.failures else 0


def run_delete(container: Container, args: argparse.Namespace) -> int:
    found = container.sources.delete(args.uri)
    print(f"deleted {args.uri}" if found else f"no source is named {args.uri}")
    return 0 if found else 1


def run_export_seed(container: Container, args: argparse.Namespace) -> int:
    vectors = DatabaseLookup(container.database).all_of(DOCS_COLLECTION)
    about = {"docs_commit": args.docs_commit, "licence": "derived from Aiven's docs, CC BY 4.0"}
    write_seed(args.folder, container.embedder.model, vectors, about)
    print(f"{len(vectors)} vectors written to {args.folder}")
    return 0


def run_mcp(container: Container, _: argparse.Namespace) -> int:
    from rag.entrypoints.mcp_server import serve

    serve(container)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rag", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    def add(name: str, run: Command, text: str) -> argparse.ArgumentParser:
        command = commands.add_parser(name, help=text)
        command.set_defaults(run=run)
        return command

    add("mcp", run_mcp, "serve the tools on standard input and output, for Claude Code")
    add("migrate", run_migrate, "create or update the database schema")
    add("health", run_health, "check the database")
    add("embed-check", run_embed_check, "load the embedding model and embed one sentence")
    add("verify", run_verify, "prove that every docs file is in the index; exit 1 if not")
    for name, run, text in (
        ("setup", run_setup, "create the schema and index Aiven's docs"),
        ("reindex", run_reindex, "delete the index and build it again"),
    ):
        command = add(name, run, text)
        command.add_argument(
            "--no-seed", action="store_true", help="compute every embedding here, with the model"
        )
        if name == "reindex":
            command.add_argument("--yes", action="store_true", help="really delete the index")
    add("ingest", run_ingest, "index a file, folder or URL").add_argument("target")
    add("delete", run_delete, "remove a source and its chunks").add_argument("uri")
    export = add("export-seed", run_export_seed, "write the docs' embeddings to a seed file")
    export.add_argument("folder", type=Path)
    export.add_argument("--docs-commit", default="")
    add_search_commands(add)
    add_eval_commands(add)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = Settings()
    configure_logging(args.command, settings.log_dir)
    container = Container(settings)
    try:
        return int(args.run(container, args))
    except RagError as error:
        print(error, file=sys.stderr)
        return 1
    except ValidationError as error:
        print("; ".join(problem["msg"] for problem in error.errors()), file=sys.stderr)
        return 1
    finally:
        container.close()


if __name__ == "__main__":
    raise SystemExit(main())
