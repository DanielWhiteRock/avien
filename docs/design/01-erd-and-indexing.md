# ERD and indexing

Seven tables in one Postgres database, in two groups:

- **Knowledge:** `sources`, `chunks`, `index_meta`, `ingest_runs`, `ingest_files`
- **Search traces:** `searches`, `search_results`

Evaluation questions and reports are files in the repository, not tables (see 10).

## Entity relationship diagram

```mermaid
erDiagram
    ingest_runs ||--o{ ingest_files : "checklist"
    sources |o--o{ ingest_files : "produced"
    ingest_runs ||--o{ sources : "last wrote"
    sources ||--o{ chunks : "split into"
    searches ||--o{ search_results : "returned"
    chunks |o--o{ search_results : "appeared in"

    sources {
        uuid id PK
        text uri UK "repo path, URL, or text:name"
        text kind "file, url, text"
        text collection "aiven-docs, user"
        text title
        text public_url "where a person can read it, if known"
        text media_type "rst, markdown, html, text, pdf"
        text content "the page after includes and variables are resolved"
        text content_sha256 "detects changes"
        int chunker_version
        int chunk_count
        int uncovered_chars "text that reached no chunk; expected 0"
        uuid last_ingest_run_id FK
        timestamptz created_at
        timestamptz updated_at
    }
    chunks {
        uuid id PK
        uuid source_id FK
        int ordinal "order in the document"
        text origin_path "file the text came from, e.g. includes/config-kafka.rst"
        text_array heading_path "page title, section, subsection"
        int char_start "into sources.content"
        int char_end
        text content "what Claude receives"
        int token_count
        text embed_sha256 "hash of the exact text embedded"
        vector embedding "384 dimensions, unit length"
        text_array identifiers "max_connections, log.retention.ms"
        text keyword_text "cleaned text, with every name also split into words"
        text heading_text "headings, for the higher weight"
        tsvector search_vector "headings weight A, body weight B"
    }
    index_meta {
        bool id PK "always true: one row"
        text embedding_model
        text embedding_revision
        int embedding_dimension
        timestamptz created_at
    }
    ingest_runs {
        uuid id PK
        text origin "setup, mcp, cli"
        text target "folder, path, URL or text name"
        text status "running, succeeded, partial, failed"
        int files_scanned "expected number of ingest_files rows"
        int chunks_written
        int embeddings_reused
        int embeddings_computed
        text error "run-level problem, if any"
        timestamptz started_at
        timestamptz ended_at
    }
    ingest_files {
        uuid id PK
        uuid ingest_run_id FK
        text uri
        text status "pending, indexed, unchanged, merged, empty, failed"
        uuid source_id FK "null for merged, empty, failed"
        text_array merged_into "pages that include this file"
        text reason "for empty and failed"
        timestamptz finished_at
    }
    searches {
        uuid id PK
        text origin "mcp, cli, eval"
        text query
        int top_k
        text collection "filter, if any"
        jsonb config "retrievers, weights, reranker"
        jsonb timings_ms "embed, vector, keyword, fuse, rerank, total"
        bool weak_match "nothing was really close"
        text error
        timestamptz created_at
    }
    search_results {
        uuid id PK
        uuid search_id FK
        int rank
        uuid chunk_id FK "null once the chunk is replaced"
        text source_uri "copied, so old traces stay readable"
        text_array heading_path
        int char_start
        int char_end
        real score "fused"
        real similarity "cosine"
        jsonb ranks "position per retriever"
    }
```

## Linking a chunk to its file

Three columns do this, and each answers a different question:

| Column | Example | Answers |
|---|---|---|
| `sources.uri` | `docs/products/kafka/reference/advanced-params.rst` | Which page is this? Shown as the citation |
| `chunks.origin_path` | `includes/config-kafka.rst` | Which file would I edit? |
| `chunks.char_start`, `char_end` | `18204`, `18611` | Where exactly in the page is it? |

`sources.content` holds the text *after* includes and variables are resolved, because that is the
page a reader sees. Offsets always point into it, and
`content[char_start:char_end] = chunks.content` is an invariant with a property test.

## Constraints

| Table | Constraint | Why |
|---|---|---|
| `sources` | unique `(uri)` | Ingesting the same thing twice updates it |
| `chunks` | unique `(source_id, ordinal)`; foreign key cascades on delete | Replacing a source leaves no orphans |
| `chunks` | check `char_end > char_start` | Offsets are sane |
| `ingest_files` | unique `(ingest_run_id, uri)` | One outcome per file per run |
| `index_meta` | primary key fixed to `true` | One embedding model per database; mixing models makes distances meaningless |
| `search_results` | unique `(search_id, rank)`; `chunk_id` set null on delete | Traces survive re-ingestion |
| All enum-like columns | check on allowed values | A typo cannot reach the table |

## Indexes

| Index | Serves |
|---|---|
| GIN on `chunks (search_vector)` | Keyword search |
| GIN on `chunks (identifiers)` | Exact parameter and setting names |
| `chunks (embed_sha256)` | Reuse an embedding already in the database |
| `ingest_files (ingest_run_id, uri) where status = 'pending'` | Next file to process |
| `sources (collection, uri)` | `list_sources` and collection filters |
| `searches (created_at desc)` | `rag traces` |

### Why there is no vector index

An exact scan of 6,000 vectors took 37 ms in our measurement, and it always finds the true
nearest neighbours. An HNSW index is approximate, so it would trade away recall to save time
nobody would notice. At 60,000 vectors the scan took 400 ms. That is when the index
pays off; see [11](11-scaling-path.md).

## Schema creation

Alembic migrations run in the `setup` container before anything else starts. The first
migration creates the `vector` extension and all tables. Nobody runs SQL by hand.
