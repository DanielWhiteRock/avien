# Data flow

## Ingestion: from a file to searchable chunks

The Aiven docs, a reviewer's file, a URL and pasted text all take this one path.

```mermaid
flowchart TD
    A[ingest: text, path, folder or URL] --> A2[Scan: one pending checklist row per file]
    A2 --> B[SourceLoader: fetch bytes, detect type]
    B --> C{content_sha256 and<br/>chunker version unchanged?}
    C -->|yes| Z[Mark unchanged]
    C -->|no| D[DocumentParser: sections with headings and offsets]
    D --> E[Chunker: at most 450 tokens, inside one section]
    E --> F[Add heading path, hash the exact text to embed]
    F --> G{Vector known for this hash?}
    G -->|in the database| J
    G -->|in the seed file| J
    G -->|no| I[bge-small on CPU]
    I --> J[One transaction: upsert source, replace its chunks, mark the file indexed]
    J --> K[(Postgres)]
```

The two lookups belong to a `ReusingEmbedder` that wraps the real one, so ingestion does not
know seeding exists.

### What counts as the whole repo

Every `.md` and `.rst` file at the pinned commit, all 845, is loaded. Files in `includes/` that
another page includes are indexed as part of that page, not a second time on their own: alone,
a section titled `ip_filter` does not say which product it belongs to.

### How we know everything was digested

The scan writes one `pending` row per file *before* any work starts, so the expected total exists
independently of what gets processed. Each row ends in exactly one state:

| Status | Meaning |
|---|---|
| `indexed` | Has its own source and chunks |
| `unchanged` | Same content as the last run; source and chunks already present |
| `merged` | Indexed as part of the pages in `merged_into` |
| `empty` | No text to index; `reason` says why |
| `failed` | `reason` holds the error |

`make verify-ingest` (and the end of every setup) checks three things:

1. **Every file.** Files on disk = checklist rows = `files_scanned`, with none pending or failed. For
   Aiven's docs that is 797 indexed pages, 27 files merged into the pages that include them, and 21 that hold only a title: 845.
2. **Checklist against data.** Every `indexed` or `unchanged` row has a source whose `chunk_count`
   equals its actual rows in `chunks`.
3. **All the text.** `uncovered_chars` is 0 for every file: apart from headings, which are kept in
   `heading_path`, every non-blank character is inside a chunk. This catches a parser that silently
   drops a table, which file counts cannot.

A problem is reported with the file's name. `list_sources` reports the totals too.

### Parsing

| Type | Handling |
|---|---|
| RST | Own small line-based parser: headings, `include`, `literalinclude`, substitutions such as `\|vm_overhead\|`, and roles such as `:doc:` reduced to their text when embedding |
| Markdown | Headings outside code fences |
| HTML | Main content converted to Markdown, then the Markdown parser |
| PDF | Text per page; each page is a section |
| Plain text | One section, split on paragraphs |

RST does not assign fixed levels to heading symbols, so levels are inferred per file in order of
appearance. An included file is parsed with its parent's heading context.

### Chunking rules

1. A section is a chunk. A chunk never crosses a section boundary.
2. A section over 450 tokens is split between paragraphs, then list items, then lines. Pieces
   of one section overlap by about 50 tokens.
3. Code blocks and tables are split only between lines or rows, and only when they do not fit.
4. Sections with no text of their own (a heading above sub-headings) produce no chunk.
5. Tokens are counted with the embedding model's own tokenizer, including the heading prefix.
   The model's limit is 512; 450 leaves room for the prefix and special tokens.

### What is embedded and what is shown

| Text | Example | Used for |
|---|---|---|
| Embedded | `Advanced parameters for Aiven for Apache Kafka® > ip_filter` + body | The vector and the keyword index |
| Shown | The page's own text, with includes and variables resolved and other markup kept | Claude, and the path it cites |

### The seed file

`seeds/embeddings/bge-small-en-v1.5.npz` holds hashes and half-precision vectors: about
4,330 × 384 × 2 bytes, or 3.3 MB. A manifest records the model, its revision, the docs commit
and the chunker version.

- The key is the hash of the embedded text, so a stale seed can never give a wrong vector. It
  can only miss, and a miss is computed.
- `rag setup --no-seed` ignores the file and embeds everything with the model in the container, so
  anyone can check that the shortcut changes nothing (about 16 minutes on our CPU).
- Setup logs `embeddings_computed`. For the Aiven docs it must be 0; a test fails the build
  otherwise.
- `make seed-embeddings` regenerates the file after the chunker or model changes.

## Search: from a question to ranked passages

```mermaid
flowchart LR
    Q[Query] --> E[Embed with bge's query prefix]
    E --> V[VectorRetriever: 50 nearest, exact scan]
    Q --> K[KeywordRetriever: any word, ranked, top 50]
    Q --> I[IdentifierRetriever: exact names, top 50]
    V --> F[Rank fusion]
    K --> F
    I --> F
    F --> R{Reranker on?}
    R -->|experiment| X[Cross-encoder]
    R -->|default| D
    X --> D[Drop near-duplicates, keep top 8]
    D --> T[(Trace: searches, search_results)]
    D --> O[Passages with path, headings, scores]
```

- **Fusion** uses ranks, not scores: each list adds `1 / (60 + rank)`. Cosine similarity and
  text rank have different scales, and this avoids inventing a conversion between them.
- **Keyword search** matches *any* word of the question and ranks by how well it matches.
  Postgres's default question parser requires *every* word; we measured it missing a correct
  passage for that reason.
- **Identifier search** runs only when the query contains something shaped like a name
  (`max_connections`, `log.retention.ms`, `--plan`). Postgres splits `max_connections` into ordinary
  words, so it matches too much; it keeps `log.retention.ms` whole, so "log retention" does not match
  it. Identifiers are therefore stored whole and, in the keyword index, also split. It must earn its place in the evaluation, like the reranker.

Claude Code reads the passages, searches again if it needs to, and writes the answer. That step is
outside our server.

## Where each piece of data lives

| Data | Stored in | Written by | Read by |
|---|---|---|---|
| Aiven docs files | `docs` volume | `docs` container | `setup` |
| Full text and chunks | `sources`, `chunks` | Ingest use case | Search, `get_source` |
| Seed vectors | `seeds/embeddings/` in the image | `make seed-embeddings` | Ingest |
| Model files | The image | Docker build, checksum verified | Embedder |
| Search traces | `searches`, `search_results` | Search use case | `rag traces`, `rag trace`, metrics |
| Question sets | `evals/*.jsonl` in git | People and authoring agents | Evaluation |
| Reports | `eval_reports/*.json` in git | Evaluation command | People: `eval_reports/SUMMARY.md` |
| Logs | `logs` volume, JSON lines | Every process | `make logs`, `make logs-check` |

## Data that leaves the machine

- Claude Code sends the passages it receives to Anthropic, as with any MCP tool.
- Ingesting a URL makes a request to that URL.

Embedding and search are entirely local.
