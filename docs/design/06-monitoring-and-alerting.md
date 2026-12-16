# Monitoring and alerting

Every search is stored, so most metrics are queries over `searches` and `search_results`.

## What can be inspected

| Question | Where |
|---|---|
| Why did Claude get this passage? | `rag trace <search id>`: rank in each retriever, fused score, similarity |
| Was everything digested? What failed? | `make verify-ingest` ("845 / 845 files"), `ingest_files` |
| Is retrieval getting better or worse? | `eval_reports/SUMMARY.md`, per commit |
| What went wrong just now? | `make logs` |

## Measuring points

```mermaid
flowchart LR
    I[Ingest] -->|M1 pages, failures, embeddings computed| DB[(Postgres)]
    Q[Query] -->|M2 embed ms| V[Vector]
    Q --> K[Keyword]
    V -->|M3 ms| F[Fuse]
    K -->|M4 ms| F
    F -->|M5 total ms, weak matches| R[Results]
```

## Metrics

| Stage | Metric | Reveals |
|---|---|---|
| Ingest | Files by status; characters left out of chunks | A parser problem, or an incomplete run |
| Ingest | Embeddings reused and computed | A stale seed file |
| Search | p50 and p95, total and per step | Which step to speed up |
| Search | Share of `weak_match` | Questions the docs do not cover |
| Search | Share of top-8 results found by only one retriever | Whether a retriever is pulling its weight |
| Quality | Scores per commit | A change that hurt retrieval |

`rag metrics` prints them as JSON.

## Alerts

No alerting service runs. `make logs-check` exits 1 when a condition in this table holds, and
`SUMMARY.md` says "ALERT IS ON" for the quality ones. Thresholds are starting points.

| Alert | Threshold | First action |
|---|---|---|
| Critical log line | 1 or more | Read the event and its ids |
| Incomplete ingest | Any file pending or failed, or any text left out, in the last run | Open the named files |
| Embeddings computed during setup | More than 0 | Run `make seed-embeddings` |
| Slow search | p95 over 500 ms | Look at the step timings |
| Retrieval dropped | Evidence in the top 8 below 0.90, or 2 or more questions lost since the baseline | Compare the failed questions |
| Answers dropped | Below 0.90 correct | Read the judge's findings |

## Logs

One JSON line per event, to standard error and to `<LOG_DIR>/<process>.log` (`setup`,
`mcp`, `eval`). Each line carries the ids needed to find its trace.

| Event | Fields |
|---|---|
| `ingest started`, `ingest finished` | Run id, counts, duration |
| `source written`, `source unchanged`, `source failed` | URI, chunks, reason |
| `search finished` | Search id, origin, step timings, result count, weak match |

`critical` is reserved for what a person must act on: database unavailable, model mismatch, model
files missing, invalid settings.
