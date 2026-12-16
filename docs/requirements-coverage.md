# Requirements coverage

Every requirement in the assignment, how it is met, and the proof. The last column is the task in the
[plan](superpowers/plans/2026-12-16-rag-mcp.md).

## Knowledge base

| The assignment says | How we meet it | Proof | Task |
|---|---|---|---|
| "Ingest the whole repo (the Markdown and RST content), not a subset" | All 845 `.md` and `.rst` files at the repository's last commit | `rag verify`: 845 of 845; [no text is lost](../tests/quality/test_corpus_chunks.py) | 3, 9 |
| "It is a few million tokens" | We count 0.95 million in those files with bge's tokenizer. The gap is stated in [assumptions and limits](assumptions_limitions.md) | Script output in the decisions log | 12 |
| "the server has to retrieve well" | Hybrid search, tuned on measured results | [Scores](../eval_reports/SUMMARY.md) | 13, 14, 17 |
| "questions whose answers live in specific pages, for example a configuration parameter, a limit, or a step in a how-to guide" | Those are the question kinds in both sets. Parameters are tied to their product; hidden variables are resolved | [Scores by kind](../eval_reports/SUMMARY.md) | 3, 13 |

## Tools

| The assignment says | How we meet it | Proof | Task |
|---|---|---|---|
| `ingest` accepts text | `text` + `name` | MCP test over stdio | 11 |
| `ingest` accepts a file path | Files in `./inbox`; for any other path the error tells Claude where to copy it | [Claude Code session](../scripts/claude_smoke.sh) that starts from a path outside the inbox | 8, 11 |
| `ingest` accepts a URL | Web pages, raw files, GitHub file links, PDFs | Tests against a local HTTP server | 8 |
| "documents larger than a single embedding context" | Chunks of at most 450 tokens | Property test; a 175 KB page from the corpus | 5 |
| `search` returns "the most relevant chunks with their source" | Passages with path, URL, headings | MCP test | 10, 11 |
| `list_sources` returns "what has been ingested" | Totals and a page of sources | MCP test | 11 |

## Requirements

| The assignment says | How we meet it | Proof | Task |
|---|---|---|---|
| "Works with Claude Code over stdio" | `docker exec -i aiven-rag-app rag mcp` | [Scripted session](../scripts/claude_smoke.sh) | 11 |
| "local open source model that runs inside the container" | bge-small-en-v1.5, in the image | Runs with the network off | 6 |
| "No API key should be required" | None exists | `.env` is optional | 12 |
| Hosted provider "is optional" | Not built; `Embedder` is the place for it | — | — |
| "PostgreSQL with the pgvector extension" | `pgvector/pgvector:pg16` | Integration tests | 7 |
| "one command brings up both the database and the server" | `docker compose up -d --build` | Started from an empty Docker in 2 min 31 s | 1, 16 |
| "Data must persist across restarts" | Named volume | Ingest, `down`, `up`, search | 9 |
| "Keep other external dependencies to what you can justify" | Each is justified in design document 08 | Review | 1 |

## Deliverables

| The assignment says | How we meet it | Task |
|---|---|---|
| Source, `Dockerfile`, `docker-compose.yml` | In the repository | 1 |
| README: running "in under 10 minutes, without asking you questions" | 2 min 31 s from an empty Docker, downloads included | 12, 16 |
| README: "how the schema is created" | Migrations run by the `setup` container; stated | 12 |
| README: "exact MCP config snippet" for "Claude Desktop / Claude Code" | Claude Code in the README; Desktop, which needs the full path to `docker`, in the [extended README](../readme_extended.md) | 12 |
| README: "Required environment variables and where to get them" | None required, as the README says; optional ones are in the [extended README](../readme_extended.md) | 12 |
| README: "short example session" | Real questions with real output | 12 |
| Live demo and code walk-through | `docs/demo.md`, rehearsed | 16 |
| "explain what you would change" at 10x content, 10x requests, frequent changes | [Design document 11](design/11-scaling-path.md), linked from the README | 12 |
| "If something is unclear, make a reasonable assumption and write it down in the README" | The main ones in the README, the rest in [assumptions and limits](assumptions_limitions.md) | 12 |
| Email to both reviewers, subject "Home assignment - \<your-name\>", with repository access | Daniel sends it | 18 |

## Evaluation criteria

| Criterion | What we do about it |
|---|---|
| Runs from the README on the first try | Rehearsal; only Docker needed; Built on the reviewer's own machine, so for its own processor |
| "Retrieval quality on a few documents we bring" | Markdown, RST, HTML, text and PDF; [a test set that is not Aiven's](../tests/quality/test_foreign_documents.py) |
| Code clarity and structure | Layers checked by a tool, small files, strict types |
| Honesty about limits | Main limits in the README, all in [assumptions and limits](assumptions_limitions.md); the first held-out score published as it is |
| Quality of reasoning | Decisions log with measurements and the cost of being wrong |

## Assumptions

1. **Docs version.** The repository is marked as Aiven's former documentation; its last commit is from
   January 2024. We use it because the assignment names it. Answers can differ from today's docs.
2. **Docs are loaded at startup**, not by asking Claude to ingest them.
3. **The seed file is a cache.** It holds vectors made by the same model that ships in the container. New
   documents and all questions are embedded live. `rag setup --no-seed` rebuilds everything.
4. **File paths** refer to `./inbox`, because a container cannot see the rest of the disk.
5. **Included files** are indexed inside the pages that include them, not a second time alone.
6. **English only**, and PDFs must contain text.
7. **One user, one machine.** No login.

## What the audit changed

| We had assumed | Problem | Now |
|---|---|---|
| Reviewers would put files in `./inbox` | They will type any path on their disk | The error gives Claude the exact folder to copy to; tested with Claude Code |
| Error messages reach Claude | The SDK hides ordinary exceptions; we tested it | Known errors use `ToolError` |
| Seeded vectors need no explanation | They could look like skipping the local model | Disclosed, with a command that rebuilds them |
| The Claude Code snippet also works in Claude Desktop | Desktop may not find `docker` on its path | A separate snippet. Not tested, and both README pages say so |
| Testing on this Intel Mac is enough | Reviewers may use Apple silicon | An ARM image builds, but the embedding model was not run on ARM |
| A URL is a web page | It may be a GitHub link | File links work; repository links get an explanation |
| A web UI was needed | The assignment never asks for one | Removed |

## Beyond the assignment

The assignment does not ask for question sets, a judge, traces or a completeness check. They are here
because it does ask to "measure, and explain".

## Open risks

- Nothing was run on a real Apple silicon Mac. The image builds on the machine that runs it; for ARM we only
  checked, under emulation, that it builds and starts.
- Answer quality depends on the reviewer's Claude model, which we do not control.
