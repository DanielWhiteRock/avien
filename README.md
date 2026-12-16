# Aiven docs knowledge base, as an MCP server

Ask Claude a question about Aiven and it answers from the documentation, naming the page it used. You can
add your own documents too.

All 845 Markdown and reStructuredText files of Aiven's [`devportal`](https://github.com/aiven/devportal) are
indexed. Everything runs in Docker: the server, Postgres with pgvector, and an open-source embedding model.
**There is no API key and nothing to configure.**

## Run it

You need Docker with Compose, about 2 GB of disk, and [Claude Code](https://code.claude.com/docs).

```bash
git clone https://github.com/DanielWhiteRock/avien.git aiven-rag-mcp
cd aiven-rag-mcp
docker compose up -d --build
```

The first start took 2 minutes 31 seconds on my laptop. It creates the schema and indexes the docs.

## Connect Claude

Start `claude` in this folder and accept the server. It is already set up in [`.mcp.json`](.mcp.json):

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

For Claude Desktop or other folders, see [Connect Claude](readme_extended.md#connect-claude).

## Try it

> **How many connections can I open per GB of RAM on an Aiven for MySQL plan with 2 GB?**
>
> […] you can open **75 connections per GB**. For 2 GB that gives 75 × 2 + 1 = **151 connections**. […]

To add a document, put it in [`inbox/`](inbox) and say "ingest notes.md". A web address or pasted text
works too.

| Tool | What it does |
|---|---|
| `ingest` | Adds a document from text, a file or a URL |
| `search` | Returns the best passages for a question, with their sources |
| `list_sources` | Lists what is in the index |
| `get_source` | Reads more of a document around a passage |

## How it works

1. **Ingest:** each document is split by its headings into chunks of at most 450 tokens, embedded, and
   stored in Postgres.
2. **Search:** three searches run for each question: by meaning, by words, and by exact names such as
   `max_connections`. Their results are merged into one list.
3. **Answer:** Claude gets the best 8 passages and answers from them.

## How good is it?

Measured on 100 held-out questions, asked once after the build was frozen:

| | |
|---|---|
| Search found the right passage | **83 of 90 (92%)** |
| Expected facts that Claude's answers stated | 137 of 137 |
| Questions without an answer in the docs that Claude declined | 10 of 10 |
| Answers that added a detail the docs do not state | **22 of 100** |

The last row is the main weakness. I have since made the server's instructions clearer, which helped on a
small sample. Models wrote the questions and judged the answers; no person has reviewed them yet.

## Know before you use it

- The docs are from January 2024, so answers can differ from Aiven's site today.
- It is built for one user on one machine, with no login.
- I tested it with Claude Code on an Intel Mac, not with Claude Desktop or on Apple silicon.

## Learn more

- [The details](readme_extended.md): configuration, full results, troubleshooting, code layout, and all
  design documents
- [Assumptions and limits](docs/assumptions_limitions.md)
- [Technology and trade-offs](docs/design/09-technology-and-tradeoffs.md): why I chose each part
- [Scaling path](docs/design/11-scaling-path.md): what I would change at 10x
