"""Commands to search, and to see afterwards what a search did."""

import argparse
import json
from collections.abc import Callable
from uuid import UUID

from rag.domain.search_types import SearchOrigin, SearchQuery
from rag.entrypoints.wiring import Container

type Command = Callable[[Container, argparse.Namespace], int]
_PREVIEW = 300


def run_search(container: Container, args: argparse.Namespace) -> int:
    query = SearchQuery(
        text=args.query, top_k=args.top_k, collection=args.collection, origin=SearchOrigin.CLI
    )
    result = container.search.run(query)
    for item in result.passages:
        print(f"{item.rank}. {item.source_uri}  [{' > '.join(item.heading_path)}]")
        print(f"   score {item.score:.4f}, similarity {item.similarity:.2f}, ranks {item.ranks}")
        text = " ".join(item.content.split())
        print(f"   {text[:_PREVIEW]}{'…' if len(text) > _PREVIEW else ''}")
    if result.weak_match:
        print("Weak match: nothing in the index is really close to this question.")
    print(f"search {result.search_id}, {result.timings_ms['total']:.0f} ms")
    return 0


def run_traces(container: Container, args: argparse.Namespace) -> int:
    for item in container.traces.searches(args.limit):
        weak = "  WEAK" if item.weak_match else ""
        print(
            f"{item.created_at:%Y-%m-%d %H:%M:%S}  {item.search_id}  {item.origin:4}  "
            f"{item.total_ms:6.0f} ms  {item.result_count:2} results{weak}  {item.query[:80]}"
        )
    return 0


def run_trace(container: Container, args: argparse.Namespace) -> int:
    trace = container.traces.search(args.search_id)
    if trace is None:
        print(f"there is no search {args.search_id}")
        return 1
    print(trace.model_dump_json(indent=2))
    return 0


def run_metrics(container: Container, _: argparse.Namespace) -> int:
    print(json.dumps(container.traces.metrics(), indent=2, default=str))
    return 0


def add_search_commands(add: Callable[[str, Command, str], argparse.ArgumentParser]) -> None:
    search = add("search", run_search, "search the index, as Claude does through MCP")
    search.add_argument("query")
    search.add_argument("--top-k", type=int, default=8)
    search.add_argument("--collection")
    traces = add("traces", run_traces, "list the latest searches")
    traces.add_argument("--limit", type=int, default=20)
    trace = add("trace", run_trace, "show one search: ranks, scores and timings")
    trace.add_argument("search_id", type=UUID)
    add("metrics", run_metrics, "counts and response times")
