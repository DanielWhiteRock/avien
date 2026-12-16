# Technology selection and trade-offs

Measured numbers come from section 3 of the spec.

## Main decisions

| Decision | Alternatives | Why this | What we give up |
|---|---|---|---|
| bge-base-en-v1.5 (768) | MiniLM; bge-small; nomic-embed-text | 512-token input fits our chunks. MiniLM's 256 would cut 26% of sections. Seeding removes the cost of slow indexing | 436 MB in the image; a third of bge-small's speed on new documents. To be confirmed against bge-small |
| ONNX Runtime | PyTorch; Ollama container | One small library, runs on Intel and ARM | We own pooling and normalisation, so we test them against a reference |
| One chunk per section, 450-token cap | Fixed windows; whole pages; LLM-made chunks | Half of the sections are under 130 tokens and already cover one topic | Small chunks can lack context; the heading prefix and `get_source` compensate |
| Heading path added to embedded text | Body only; LLM-written context per chunk | Free and deterministic. Tells Kafka's `ip_filter` from MySQL's | Repeated words make sections of one page look alike |
| Includes resolved into pages | Index each file as it is | Parameter text has no product name on its own | Our own RST parser to maintain |
| Hybrid search with rank fusion | Vectors only; weighted scores | Exact names and paraphrases both occur; ranks need no calibration | Ignores how strongly each retriever matched |
| Postgres full text with OR | BM25 extension; a search engine | Nothing to add | Common words count as much as rare ones |
| Exact vector scan | HNSW; IVFFlat | Perfect recall in 37 ms | Must change at about 10x |
| Seed vectors by content hash | Database dump; embed on first run | The first run proves the real ingest path; a stale seed cannot be wrong, only slow | 8 MB binary in git, rewritten when chunking changes |
| A checklist table as the ingest queue, one worker | Message broker; plain loop; worker pool | Proves completeness and resumes after a kill. Seeded vectors leave little slow work to spread | New documents are embedded one at a time |
| Clone the docs in a container | Bundle the text; clone with make | Reviewers need only Docker; always the true upstream text | First start needs network and GitHub |
| `docker exec` into a running container | `docker run` per session; HTTP bridge | Fast start, simple config | A model copy in memory per Claude session |
| No web UI | Chat page with its own LLM | The reviewers test through Claude Code; effort goes to retrieval | Traces and reports are read in a terminal or on GitHub |
| Files reach the server through `./inbox` | Mount the home folder | The server, and so a hostile document, can never reach private files | One extra copy, which Claude Code does itself |
| Evaluation finds evidence quotes, not chunk ids | Label chunk ids | Labels survive a change of chunking, so chunking can be compared | Answers worded two ways need several quotes |
| Psycopg and SQL | SQLAlchemy ORM | The queries are the core of the system and should be readable | More mapping code |

## Decisions the evaluation will make

| Question | Compared | Rule |
|---|---|---|
| Does keyword search help? | Vector only / keyword only / hybrid | Keep hybrid only if it beats vector only |
| Does identifier search help? | Hybrid with and without | Remove it if it fixes no golden question |
| Is bge-base worth it? | bge-base / bge-small | Switch to small if it loses at most 1 question |
| Is the reranker worth it? | With and without | Net gain of at least 4 questions, p95 under 1 second |
| Chunk cap | 256 / 450 | The better one; on a tie, 450 |

bge-small has 384 dimensions and a database holds one model, so each model gets its own evaluation
database in the same Postgres container.

Each result goes into this document with its report, including the ones that prove us wrong.
