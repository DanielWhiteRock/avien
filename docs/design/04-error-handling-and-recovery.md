# Error handling and recovery

Two rules cover most cases:

1. A source is replaced completely or not at all. Readers never see half a document.
2. A tool error tells Claude what to do next, not just what broke.

## Error taxonomy

| Error | Detected by | What the caller sees | State afterwards |
|---|---|---|---|
| File path not visible in the container | `FileLoader` | The host path of the inbox and what to do: copy the file there and retry, or pass its text. Claude Code can do either by itself | Nothing written |
| URL of a GitHub repository | `UrlLoader` | Links to single files work; for `aiven/devportal`, that it is already loaded | Nothing written |
| Unexpected exception in a tool | MCP adapter | A short message with a log reference | Full trace in the log |
| Path outside the allowed folders | `FileLoader`, after resolving links | Refused, with the allowed folders | Nothing written |
| Unsupported type (image, archive) | Loader | The list of supported types | Nothing written |
| PDF without text | `PdfParser` | "No text found; scanned PDFs are not supported" | Nothing written |
| Document over the size limit | Loader | Limit and actual size | Nothing written |
| URL unreachable, timeout, 4xx or 5xx | `UrlLoader` | Status and URL | Nothing written |
| URL points to a private address | `UrlLoader` | Refused | Nothing written |
| Missing `include` target | `RstParser` | A warning in the log | Page ingested without that part |
| One page of a folder fails to parse | Ingest use case | Run ends `partial`; the file is named | Its checklist row is `failed` with the reason; other pages are ingested |
| Some text reached no chunk | Coverage check | File named, with the number of characters | File stays searchable; `make verify-ingest` fails |
| Empty query, `top_k` out of range | Input validation | Which field and what is allowed | Nothing written |
| Nothing ingested yet | Search use case | "The index is empty; run ingest first" | Trace saved |
| Nothing similar found | Search use case | Passages plus a `weak_match` flag | Trace saved |
| Postgres unreachable | Any use case | "Database unavailable; is docker compose up?" | Nothing written |
| Saving a search trace fails | Search use case | Results are returned normally; a warning is logged | No trace |
| Database built with another embedding model | Startup check | Refuses to start; explains how to rebuild | Untouched |
| Seed file missing or corrupt | `ReusingEmbedder` | Warning; vectors are computed instead | Correct but slow |

`weak_match` is set when the best similarity falls below a threshold chosen from the golden set's
unanswerable questions. It is a hint to Claude, not a filter.

The MCP SDK hides the text of ordinary exceptions: the client sees only "Error executing tool". We
tested this. Known errors are therefore converted to the SDK's `ToolError`, whose text does reach Claude.

## One document's path through failure

```mermaid
flowchart TD
    A[Load and parse] -->|fails| F[Checklist row failed, old version stays]
    A --> B[Chunk and embed, no transaction open]
    B -->|process killed| N[Nothing written, old version stays]
    B --> C[Transaction: lock URI, upsert source, replace chunks, mark file]
    C -->|fails| R[Rollback, old version stays]
    C --> D[Committed: new version visible at once]
```

Embedding happens before the transaction opens, so a slow embed never holds a lock.

## Recovery scenarios

**Setup is killed halfway through the docs.** Run `docker compose up -d` again. The same run
continues with the files still `pending`. No cleanup is needed.

**The database restarts during a session.** The connection pool reconnects. The call in flight
fails with a clear message and the next one works.

**The docs clone fails (no network).** `docs` exits non-zero and Compose reports it. If an earlier
run filled the volume, the clone step is skipped and no network is needed.

**Claude Code is closed mid-ingest.** The process ends. The source being written keeps its old
version.

**Someone changes the embedding model.** Startup refuses with an instruction. `rag reindex` rebuilds
from `sources.content`, so nothing has to be downloaded again.

## What recovery does not cover

- A deleted database volume. The Aiven docs come back by themselves; the user's own documents do not.
- A source removed upstream. It stays until `rag delete <uri>`, or a folder ingest with `--prune`.
