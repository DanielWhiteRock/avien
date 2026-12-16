# Aiven docs knowledge base, as an MCP server

Ask Claude a question about Aiven and it answers from the documentation, with the page it used. Ask it
to add your own documents and it answers from those too.

This is an MCP server with a Postgres + pgvector database, both in Docker. All of Aiven's
[`devportal`](https://github.com/aiven/devportal) docs are indexed at the first start: 845 Markdown and
reStructuredText files. Embeddings are computed by an open-source model inside the container. There is no
API key and nothing to configure.

## Run it

You need Docker with Compose, about 2 GB of disk, and [Claude Code](https://code.claude.com/docs).

```bash
git clone https://github.com/DanielWhiteRock/avien.git aiven-rag-mcp
cd aiven-rag-mcp
docker compose up -d --build
```

The command returns when the docs are indexed and the server is ready. From an empty Docker, downloads
included, that took **2 minutes 31 seconds** on my Intel laptop. Later starts take seconds and work
offline with `docker compose up -d`. To see that nothing is missing:

```bash
docker exec aiven-rag-app rag verify
```

```
845 of 845 files accounted for
complete
```

## Connect Claude

**Claude Code.** Start `claude` in this folder: it finds [`.mcp.json`](.mcp.json) and asks whether to use
the server. To have it in every folder instead:

```bash
claude mcp add --scope user aiven-rag -- docker exec -i aiven-rag-app rag mcp
```

Or paste this into the `.mcp.json` of any project:

```json
{
  "mcpServers": {
    "aiven-rag": {
      "command": "docker",
      "args": ["exec", "-i", "aiven-rag-app", "rag", "mcp"]
    }
  }
}
```

`/mcp` in Claude Code shows whether it is connected.

**Claude Desktop.** Open Settings, Developer, Edit Config, and add the same server with the full path to
Docker, because Desktop may not find it otherwise. `which docker` prints the path. Then restart Desktop.

```json
{
  "mcpServers": {
    "aiven-rag": {
      "command": "/usr/local/bin/docker",
      "args": ["exec", "-i", "aiven-rag-app", "rag", "mcp"]
    }
  }
}
```

I tested Claude Code. I did not test Claude Desktop.

## Try it

From a real session (Claude Sonnet 5.5, shortened):

> **How many connections can I open per GB of RAM on an Aiven for MySQL plan with 2 GB?**
>
> On an Aiven for MySQL plan with 2 GB of RAM, you can open **75 connections per GB**. For 2 GB that gives
> 75 × 2 + 1 = **151 connections**. […] The extra +1 is `extra_connection`, which is reserved for the
> system process.

> **Ingest the file smoke-office.md and tell me who has the spare key.**
>
> The gardener, Petra, has the spare key. Source: `inbox/smoke-office.md`, under the "Office" heading.

More to ask: *"How long does Aiven for MySQL keep binlog entries, and which setting changes that?"*, or
*"What does a Business-8 PostgreSQL plan cost?"*. The docs do not say the second one, and Claude should
tell you so.

## Add your own documents

| You have | Say to Claude |
|---|---|
| A file or a folder | Put it in [`inbox/`](inbox) and say "ingest notes.md" |
| A web page, or a link to one file on GitHub | "Ingest https://…" |
| Text | "Ingest this text as meeting-notes: …" |

It reads Markdown, reStructuredText, HTML, plain text, and PDFs that contain text. The server runs in a
container and sees only `inbox/`. If you give Claude another path, the error tells it where to copy the
file. Ingesting a document again replaces the old version.

To remove one: `docker exec aiven-rag-app rag delete inbox/notes.md`.

## The tools

| Tool | What it does |
|---|---|
| `ingest` | Adds a document from `text`, `path` or `url` |
| `search` | Returns the best passages for a question, each with its path, headings and link |
| `list_sources` | Lists what is in the index, with totals |
| `get_source` | Reads a document around a passage. Not in the assignment; it lets Claude see more context |

## How it works

```mermaid
flowchart LR
    C[Claude Code] -- "stdio, docker exec" --> M[MCP server]
    M -- ingest --> L[load] --> P[parse] --> K[split by heading,<br/>450 tokens at most] --> E[embed<br/>bge-small-en-v1.5]
    E --> D[(Postgres<br/>pgvector)]
    M -- search --> Q[embed question]
    Q --> V[by meaning]
    Q --> W[by words]
    Q --> I[by exact names]
    V & W & I --> D
    V & W & I --> F[merge the three lists] --> M
```

- **Chunks follow the document's headings**, and each is embedded together with its product and headings.
  A sentence like "Defaults to 2" says nothing without them.
- **Three searches, one list.** Vectors find other wordings, full-text search finds rare words, and a name
  index finds settings such as `max_connections`. Reciprocal rank fusion merges them.
- **The schema is created for you.** The one-shot `setup` container runs the
  [Alembic migrations](src/rag/infrastructure/postgres/migrations/versions) and then indexes the docs.
  Running it again changes nothing.
- **Data is in Docker volumes** and survives `docker compose down`. `docker compose down -v` deletes it.
- **The embeddings of the docs come with the repository** ([`seeds/`](seeds), 3.5 MB). The same model
  in the container made them, and they only save you the wait: computing them took 5 minutes on my laptop.
  Your documents and every question are embedded live. To compute everything yourself:
  `docker exec aiven-rag-app rag reindex --no-seed --yes`. This also deletes documents you added.

The design documents explain the choices: start with [docs/design](docs/design/README.md) and
[technology and trade-offs](docs/design/09-technology-and-tradeoffs.md).

## Configuration

No environment variable is required, so there is nowhere to get one from. To change a default, copy
[`.env.example`](.env.example) to `.env` and run `docker compose up -d` again.

| Variable | Default | Meaning |
|---|---|---|
| `HOST_INBOX` | `./inbox` | Folder on your disk that Claude can ingest files from |
| `SEARCH_TOP_K` | `8` | Passages per search, 1 to 20 |
| `EMBED_THREADS` | `4` | CPU threads for the embedding model |
| `MAX_DOCUMENT_BYTES` | `10485760` | Largest document |
| `POSTGRES_PASSWORD` | `rag` | Set it before the first start. The database has no port outside Docker |
| `DOCS_COMMIT` | `9848c92…` | Version of Aiven's docs. Another version needs embeddings that are not in `seeds/` |

## How good is it?

**Does search find the right passage?** Counted as found when one of the 8 passages that Claude receives
contains the sentence with the answer.

| Questions | Found | 95% interval |
|---|---|---|
| Golden set, used for tuning | 42 of 45 (93%) | 82 to 98% |
| Held-out set, asked once after the build was frozen | **83 of 90 (92%)** | 85 to 96% |

The right passage is the first one in 60% of the cases.

**Are Claude's answers right?** Claude Sonnet answered the 100 held-out questions through this server, and
Claude Opus checked each answer against the docs.

| | |
|---|---|
| Expected facts stated | 137 of 137, none contradicted |
| Questions without an answer in the docs | 10 of 10 declined |
| Answers with a detail that the docs do not state | **22 of 100** |
| Mean score, where such details cost points | 0.92 |

So the answers are right, but about one in five added something from Claude's own knowledge without saying so.
After this run I made the server's instruction about that clearer. On 20 other questions, such answers went
from 6 to 2, and one answer left out an expected fact. That is a small sample, and I did not ask the held-out
questions again.

Know this about the numbers: models wrote all questions and judged the answers. Fresh agents that had not
seen the code wrote the held-out set, but the agent that built the search wrote the golden one, and no person
has reviewed them yet. [eval_reports/SUMMARY.md](eval_reports/SUMMARY.md) lists every question that search
missed and every answer that lost points. `make eval` repeats the search scores, and
`make eval-answers SET=group-1` scores 10 answers with your own Claude login.

## If it had to grow

| Growth | What breaks first | What I would change |
|---|---|---|
| 10x content | The exact vector scan: under 20 ms now, hundreds of ms at ten times as many | An HNSW index, checked against the exact scan with the same questions |
| 10x requests | CPU for embedding questions, and one process per Claude session | MCP over HTTP, with an embedding service that can be replicated, then read replicas |
| Docs that change often | Ingest runs inside the request | A Git webhook, and workers on the file checklist that already exists |

Unchanged documents are already skipped, and in a changed document only new chunks are embedded.
[The scaling document](docs/design/11-scaling-path.md) has the details.

## Assumptions

1. **The docs are from January 2024.** The assignment names `devportal`, which Aiven has since replaced.
   Answers can differ from Aiven's site today.
2. **The docs are loaded at the first start**, not by asking Claude to ingest them.
3. **A file path means a path in `inbox/`**, because a container cannot see the rest of your disk.
4. **Files that other pages include are indexed inside those pages**, not a second time alone (27 files).
5. **Documents are in English.**
6. **One user on one machine.** There is no login.

## Limits

- The assignment mentions a few million tokens. With this model's tokenizer I count about one million in
  the 845 files.
- Scanned PDFs are refused, since there is no text recognition. Text inside images is not read.
- A web page that needs JavaScript or a login gives an error or little text.
- Long documents take a while: my laptop embeds about 7 full chunks of 450 tokens per second, and up to
  twice as many short ones.
- I ran this on an Intel Mac. On Apple silicon Docker builds it for that processor; I could not test that.
- Word files (`.docx`) are not read. Export them as PDF or text.
- Text files in an old encoding other than Western European become unreadable. UTF-8 and UTF-16 work, and
  web pages may name their encoding.
- Every Claude session starts its own process with its own copy of the model, 300 to 500 MB of memory.
- An ingested document could contain instructions aimed at Claude. The server tells Claude to treat
  passages as text only, which lowers that risk but does not remove it.

## If something goes wrong

| What you see | What to do |
|---|---|
| Claude Code shows the server as failed | `docker compose up -d`, then reconnect with `/mcp` |
| `No such container: aiven-rag-app` | Setup is still running or failed: `docker compose logs setup docs` |
| The start fails while downloading | Run `docker compose up -d --build` again; finished steps are not repeated |
| The server is killed, or Claude loses it | Give Docker at least 4 GB of memory |
| An error says "internal error" | `make logs` |
| You want to start over | `docker compose down -v`, then the start command |

## Working on it

Only these need [uv](https://docs.astral.sh/uv/) and Python 3.12. `make check` runs the linter, types, layer
rules and tests. `rag search "…"` and `rag trace <id>` inside the container show what a search did and why.

| Folder | Contents |
|---|---|
| `src/rag/domain` | Types and rules, with no library behind them |
| `src/rag/application` | Ingest, search, browse, evaluate |
| `src/rag/infrastructure` | Postgres, the model, parsers, loaders |
| `src/rag/entrypoints` | The MCP server, the `rag` command, and the one file that connects the parts |
| `evals`, `eval_reports` | Questions and results |
| `docs` | Design documents and the [decisions log](docs/decisions-log.md) |

The docs are by Aiven, [CC BY 4.0](https://github.com/aiven/devportal/blob/main/LICENSE); `seeds/` is
derived from them. The model is [BAAI/bge-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5), MIT.
