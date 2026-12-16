# Workflow and events

## Components

```mermaid
flowchart LR
    CC[Claude Code] <-->|stdio via docker exec| M
    subgraph app [app container]
        M[rag mcp: one process per session]
    end
    M --> UC[Use cases]
    UC --> PG[(postgres)]
    D[docs: one-shot clone] --> V[(docs volume)]
    V --> S[setup: migrate, ingest]
    S --> PG
```

| Component | Responsibility |
|---|---|
| `docs` | Put the pinned commit of `aiven/devportal` in a volume; do nothing if it is there |
| `setup` | Create the schema, ingest the docs, exit |
| `rag mcp` | Translate MCP tool calls into use cases. Started by Claude Code for each session |
| `postgres` | All durable state |

The `app` container itself only waits. The server process is the one Claude Code starts in it, because
stdio needs a process per client. Every search is stored, so `rag traces` in another terminal shows
what Claude just searched for.

## First start

```mermaid
sequenceDiagram
    participant U as Reviewer
    participant C as Compose
    participant D as docs
    participant S as setup
    participant P as postgres
    participant A as app

    U->>C: docker compose up -d --build
    C->>P: start, wait until healthy
    C->>D: fetch one commit (33 MB)
    D-->>C: exit 0
    C->>S: start
    S->>P: migrations, index_meta
    S->>P: scan: 845 pending checklist rows
    loop each pending file
        S->>S: parse, chunk, hash, find vectors in the seed file
        S->>P: one transaction: chunks + checklist row
    end
    S->>P: verify: every file and all text accounted for
    S-->>C: exit 0: 845 of 845, 0 embeddings computed
    C->>A: start
    U->>A: paste the MCP config, ask a question
```

On later starts `docs` finds the commit and `setup` finds every page unchanged, so both exit
quickly.

## A Claude Code session

```mermaid
sequenceDiagram
    participant U as User
    participant CC as Claude Code
    participant M as rag mcp
    participant P as postgres

    CC->>M: docker exec -i aiven-rag-app rag mcp
    M-->>CC: tools and usage instructions
    Note over M: loads the model in the background
    U->>CC: What is the retention limit for ...?
    CC->>M: search(query)
    M->>P: vector, keyword and identifier queries
    M->>P: save the trace
    M-->>CC: 8 passages with path, headings, similarity
    opt needs more context
        CC->>M: get_source(uri, around a passage)
        M-->>CC: surrounding text
    end
    CC-->>U: answer with file paths
```

Standard output belongs to the MCP protocol. Every log line goes to standard error and the log
file; a test fails if anything else is printed.

## Ingest run states

```mermaid
stateDiagram-v2
    direction LR
    [*] --> running
    running --> running: killed, resumed by the next setup
    running --> succeeded: no file pending or failed
    running --> partial: some files failed
    running --> failed: nothing could be ingested
```

```mermaid
stateDiagram-v2
    direction LR
    state "Checklist row" as F {
        [*] --> pending: scan
        pending --> indexed
        pending --> unchanged
        pending --> merged
        pending --> empty
        pending --> failed
        failed --> pending: next run
    }
```

A setup run that was killed is resumed by the next start: its `pending` rows are exactly the work
left. The checklist is a simple queue with one worker. More workers would claim rows with
`FOR UPDATE SKIP LOCKED` (see 11).

If some files fail, setup lists them and still exits 0, so one bad page does not stop the app from
starting. `list_sources` and `make verify-ingest` show the failure.

## Concurrent ingests of one source

Each source write takes a Postgres advisory lock on its URI. The second writer waits, then sees
the same hash and skips.
