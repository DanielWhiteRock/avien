# Dependencies

Exact versions are pinned in the lockfile at build time.

## Runtime

| Dependency | Used for | Why it is justified |
|---|---|---|
| Python 3.12 | Everything | First-class MCP SDK and model tooling |
| Postgres 16 + pgvector | Storage, vector and keyword search | Required; also covers keyword search, so no second engine |
| `mcp` 2.x | MCP server | Official SDK. `FastMCP` from 1.x is now `MCPServer` |
| `onnxruntime` + `tokenizers` + `numpy` | Run bge-base | Avoids PyTorch, which is far larger |
| Pydantic + pydantic-settings | Types, validation, settings | Typed boundaries |
| `psycopg` + `pgvector` | Database access | Search is hand-written SQL; an ORM would hide the interesting part |
| Alembic (with SQLAlchemy core) | Migrations | Versioned schema |
| `httpx` | URL ingest | Control over redirects and addresses |
| `beautifulsoup4` + `markdownify` | HTML to Markdown | Reuses the Markdown parser |
| `pypdf` | Text PDFs | Pure Python |
| `structlog` | JSON logs | Ids on every line |

On Intel Macs the newest `onnxruntime` with a wheel is 1.23.2, so the project file pins that version for
that platform only. The container uses the current one on both Intel and ARM.

`tokenizers` 1.0 changed its API: a tokenizer must be compiled before it can encode. Examples
written for 0.x do not work.

## Models

| Model | Role | Runs |
|---|---|---|
| `BAAI/bge-base-en-v1.5` at revision `a5beb1e3` (ONNX, 436 MB) | Embeddings | In the container |
| `BAAI/bge-small-en-v1.5` | Challenger in the evaluation | Evaluation only |
| `cross-encoder/ms-marco-MiniLM-L-6-v2` | Reranking experiment | Evaluation only, unless adopted |
| `claude-sonnet-5-5` | Answers questions in the answer evaluation | Claude CLI on the host |
| `claude-opus-5-5` | Answer judge | Claude CLI on the host, evaluation only |

bge uses the first token's vector, normalised, and expects a fixed prefix on queries but not on
passages. Tests compare our output with reference vectors made by the original library.

## Development

| Dependency | Used for |
|---|---|
| uv | Environment and lockfile |
| pytest, pytest-cov, hypothesis | Tests; property tests for offsets and chunk limits |
| testcontainers | Integration tests on real Postgres with pgvector |
| mypy (strict), ruff, import-linter | Types, lint, layer rules |
| pip-audit | Known vulnerabilities |
| A small script | 400-line limit and 70% test share |

## Settings

Every setting has a default. **No variable is required, and no API key exists.**

| Setting | Default | Purpose |
|---|---|---|
| `HOST_INBOX` | `./inbox` | Host folder mounted for file ingest |
| `POSTGRES_PASSWORD` | `rag` | Local only; the port is not published |
| `DOCS_COMMIT` | `9848c927…` | Pinned corpus |
| `SEARCH_TOP_K` | `8` | Passages per search |
| `SEARCH_CANDIDATES` | `50` | Per retriever, before fusion |
| `RERANKER` | `none` | `none` or `cross-encoder` |
| `MAX_DOCUMENT_BYTES` | `10485760` | Ingest limit |
| `EMBED_THREADS` | `4` | CPU threads for the model |
| `JUDGE_CORRECT_FROM` | `0.9` | Score at which an answer counts as correct |

## Layers

```mermaid
flowchart TD
    EP[entrypoints: mcp, cli, wiring] --> APP[application: use cases]
    EP --> INF[infrastructure: adapters]
    APP --> DOM[domain: types, ports, pure rules]
    INF --> DOM
```

Enforced by import-linter:

- `domain` imports no framework except Pydantic.
- `application` imports only `domain`.
- `infrastructure` imports only `domain`.
- Only `entrypoints` connects implementations to ports, in one file: `wiring.py`.

## Folder layout

```
aiven-rag-mcp/
├── docker-compose.yml   Dockerfile   Makefile   README.md   .env.example
├── src/rag/
│   ├── domain/          types.py  ports/  fusion.py  chunk_rules.py  metrics.py
│   ├── application/     ingest.py  search.py  browse.py  traces.py  evaluation/
│   ├── infrastructure/  loaders/  parsers/  embedding/  postgres/  claude_cli/  reports/  logging.py
│   └── entrypoints/     wiring.py  cli.py  mcp_server.py
├── migrations/
├── prompts/             judge_v1.md
├── seeds/embeddings/    bge-base-en-v1.5.npz  manifest.json
├── evals/               golden.jsonl  heldout.jsonl  thresholds.json  AUTHORING_GUIDELINES.md
├── eval_reports/        <time>-<commit>-<kind>-<set>.json
├── tests/               unit/  contract/  integration/  quality/
├── inbox/               files for ingest by path
└── docs/
```

## Startup order

```mermaid
flowchart LR
    PG[postgres healthy] --> S[setup]
    D[docs cloned] --> S
    S --> A[app]
    A --> M[rag mcp via docker exec]
```

## Left out on purpose

| Left out | Reason |
|---|---|
| LangChain, LlamaIndex | The retrieval logic is what we are asked to show and defend |
| A separate vector database or Elasticsearch | Postgres is required and covers both |
| docutils and Sphinx | Aiven's custom directives fail without the full Sphinx build, and output loses file offsets |
| Redis, Celery | No background work needs them at this size |
| A web UI and a web framework | The reviewers use Claude Code; a page would add an LLM login for nothing they test |
| An LLM SDK | The server never calls an LLM |
| Hosted trace tools | Traces are in Postgres, next to the data they describe |
