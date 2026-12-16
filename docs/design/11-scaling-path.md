# Scaling path

The brief asks for something simple and a defensible path from there. Three kinds of growth break
three different things.

| Growth | What breaks first | First change |
|---|---|---|
| 10x content | Exact vector scan: about 20 ms now, measured 400 ms at 60,000 vectors of twice this size | HNSW index |
| 10x requests | CPU spent embedding queries | Separate, replicated embedding service |
| Frequent changes | Ingest inside the request; whole documents re-embedded | Queue and workers; reuse of unchanged chunks |

```mermaid
flowchart LR
    subgraph now [Now]
        A1[app: MCP, embedding] --> P1[(Postgres)]
    end
    subgraph later [At scale]
        G[MCP over HTTP, replicated] --> E[Embedding service]
        G --> R[(Read replicas)]
        K[Change events] --> W[Ingest workers]
        W --> E
        W --> P2[(Postgres primary)]
        P2 --> R
    end
    now ==> later
```

## 10x the content: about 50,000 chunks

1. **Add an HNSW index.** It finds approximate neighbours, so measure the loss: run the golden set with
   the index and with an exact scan, and raise `ef_search` until they agree.
2. **Watch filters.** With an approximate index, filtering by collection can leave too few results.
   Partition by collection, or use pgvector's iterative scan.
3. **Ranking gets harder before speed does.** More pages means more near-matches. This is where a
   reranker, and a real BM25 ranking, are likely to earn their cost.
4. **Embed in bulk elsewhere.** At 14 chunks per second, 50,000 chunks take about an hour on this
   CPU. Use a GPU job, or a hosted provider behind the same `Embedder` port.

Storage is not the problem: 50,000 vectors of 384 take about 75 MB. `halfvec` halves that.

## 10x the requests

1. **Move from stdio to HTTP.** Today each Claude session starts a process with its own model copy. One
   shared service over MCP's HTTP transport removes that.
2. **Split out embedding.** One query costs about 7 ms on 4 CPU threads, so one instance tops out
   near 150 queries per second before any database work. Batch queries and add replicas.
3. **Cache query embeddings**, keyed by model and text.
4. **Add read replicas.** Searches only read, except for traces.
5. **Write traces asynchronously**, then sample them.

That version also needs authentication and per-client limits.

## Content that changes often

What already works today:

- An unchanged document is detected by hash and skipped.
- In a changed document, only chunks with new text are embedded; the rest are found by hash.
- A document is swapped in one transaction, so nobody sees a mix of old and new.

What I would add:

1. **Triggers instead of full passes.** A Git webhook sends the list of changed files.
2. **More workers on the queue we have.** `ingest_files` already lists the pending work. Several workers
   need `FOR UPDATE SKIP LOCKED` to claim rows, a lease and a retry count. The ingest use case does not
   change; only its caller does.
3. **Include tracking.** Changing one file in `includes/` must re-ingest every page that uses it. Today
   a folder pass catches this because the resolved text changes; a webhook would need the dependency
   recorded.
4. **Deletions.** A folder pass removes sources whose file is gone; a webhook must send deletions too.
5. **Freshness as a metric.** Time from a change upstream to the moment it can be searched.

## Changing the embedding model

Vectors from two models cannot be compared. Add a second vector column, fill it in the background,
score both on the golden set, switch reads, then drop the old column. No downtime, and an easy way
back.

## What would not change

The ports. Each change above is a new implementation of an existing interface, or a new caller of an
existing use case.
