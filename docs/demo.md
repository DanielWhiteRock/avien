# Demo

About 10 minutes, then the code. Before the call, start clean, so that the traces show only this session:
`docker compose down -v && docker compose up -d --build`. This deletes documents that were added.

## The path

| # | Do | Shows |
|---|---|---|
| 1 | `docker exec aiven-rag-app rag verify` | 845 of 845 files accounted for |
| 2 | Open `claude` in this folder, `/mcp` | The server is connected, four tools |
| 3 | "How long does Aiven for MySQL keep binlog entries, and which setting changes that?" | A parameter: `binlog_retention_period`, in seconds, with its page |
| 4 | "How many connections can I open per GB of RAM on an Aiven for MySQL plan with 2 GB?" | A limit and a calculation: 75 per GB, 151 in total |
| 5 | "How do I turn on tiered storage for an existing Kafka topic in the console?" | Steps of a how-to guide |
| 6 | "What does TopicAuthorizationFailedError mean on Aiven for Apache Kafka?" | An exact name that vector search alone does not find |
| 7 | "What does a Business-8 PostgreSQL plan cost?" | The docs do not say, and Claude says so |
| 8 | Ask them for a document. Give Claude its path: "Add … to the knowledge base", then ask about it | `ingest` live; Claude copies the file to the inbox itself |
| 9 | "What is in the knowledge base?" | `list_sources` |
| 10 | `docker exec aiven-rag-app rag traces`, then `rag trace <id>` | Why each passage came back: rank per search, similarity, timings |
| 11 | [eval_reports/SUMMARY.md](../eval_reports/SUMMARY.md) | Scores, and the questions that search does not find |

If the network fails, only step 8 with a URL is lost. If Claude fails, `docker exec aiven-rag-app rag
search "…"` shows the same passages.

## The code, following one question

1. [`.mcp.json`](../.mcp.json) starts `rag mcp` in the running container.
2. [`entrypoints/`](../src/rag/entrypoints): the tools and their descriptions. `wiring.py` is the only file
   that knows every part.
3. [`application/search.py`](../src/rag/application/search.py): embed, three searches, fusion, trace.
4. [`postgres/retrievers.py`](../src/rag/infrastructure/postgres/retrievers.py): the three SQL queries.
5. [`domain/`](../src/rag/domain): chunk rules and rank fusion, without libraries. A tool checks that this
   layer imports nothing from the others.
6. Ingest is the same in reverse: loader, parser, chunker, embedder, one transaction per document.

## Likely questions

**Why not only vectors?** On the golden questions hybrid wins by one, 42 against 41, which is within
chance. It stays because of bare names: vectors miss `TopicAuthorizationFailedError`. It costs some order
(MRR 0.71 against 0.77), and Claude reads all 8 passages anyway.
[The measurements](design/09-technology-and-tradeoffs.md#decisions-the-evaluation-made).

**Why a small embedding model?** We planned the larger one. The small one found 41 questions against 40, is a
third of the size, and is more than twice as fast.

**Why no reranker?** Measured on the shipped search with 63 questions: the right passage is first 44 times
instead of 38, but in the 8 that Claude reads equally often, 60. It costs 0.2 to 1.4 seconds per search. For
a client that shows one result I would add it.

**Why no vector index?** A full scan of 4,336 vectors takes under 20 ms and never misses. At ten times the
content I would add HNSW and check it against the full scan.

**Isn't shipping embeddings cheating?** They are a cache, made by the model in the image and matched by
the hash of the text. `rag reindex --no-seed --yes` computes them again in about 5 minutes. Questions and
new documents are always embedded live.

**How do you know that nothing is missing?** Every file has a row in a checklist, with what happened to it.
21 files hold only a title, 27 are shown inside other pages.

**Couldn't Claude answer without the docs?** Partly, from memory. The test scores facts from this version of
the docs and marks claims that neither the passages nor the evidence support.

**What would you do next?** MCP over HTTP, so that one process serves everybody; then a webhook for
changed docs. [The scaling document](design/11-scaling-path.md).

**Is it overfitted to your questions?** Search found 93% on the tuned set and 92% on 100 new questions that
were asked once after the freeze.

**What is its weakest point?** About one answer in five added a detail that the docs do not state, while the facts
asked for were all right, 137 of 137. A clearer instruction brought it from 6 to 2 on 20 other questions.

**What are you least sure about?** Scores come from questions that models wrote. Real users ask worse
questions. And the docs are from January 2024.
