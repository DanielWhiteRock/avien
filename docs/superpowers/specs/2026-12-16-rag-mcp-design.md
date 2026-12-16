# RAG MCP server: design

Status: direction agreed with Daniel on 2026-12-16 (no UI; used as an MCP server in Claude Code).
Nothing is built yet.
Date: 2026-12-16

Expanded in [`docs/design/`](../../design/README.md). If the two disagree, this document wins.

## 1. Intent

Aiven's home assignment asks for an MCP server that lets Claude ingest content and answer
questions over it. The submission is judged on five things: it runs from the README on the
first try, it retrieves well (including on documents the reviewers bring), the code is
clear, it is honest about limits, and the reasoning behind decisions is sound.

What Daniel wants on top of the brief:

- The easiest possible start: no API key, no re-embedding the docs, one command.
- Proof, not claims: an evaluation system with 50 golden and 100 held-out questions.
- Used exactly as the reviewers will use it: as an MCP server inside Claude Code. No web UI.
- S.O.L.I.D code with typed interfaces that others can extend without breaking it.

## 2. Goals, non-goals, anti-goals

| | |
|---|---|
| **Goals** | `docker compose up -d --build`, paste one config snippet, ask a question, in under 10 minutes |
| | Right chunk in the top 8 for at least 90% of answerable golden questions |
| | Every answer points at a file and the exact passage in it |
| | Every search, from Claude Code or the command line, can be inspected afterwards |
| **Non-goals** | A web UI or chat page; multi-tenancy, login, horizontal scaling, OCR, a hosted deployment |
| | Keeping old versions of a document |
| **Anti-goals** | Rules tuned to Aiven's docs that fail on the reviewers' own documents |
| | A score we cannot reproduce from a commit |

## 3. Facts the design rests on

Measured on 2026-12-16 on the development machine (Intel i9-9880H, Docker limited to 4 CPUs).

| Fact | Value | Consequence |
|---|---|---|
| Markdown and RST files at the only relevant commit, `9848c927` (2024-01-29) | 845 (817 RST, 28 MD) | The corpus is fixed; we pin the commit |
| Corpus size with bge's tokenizer | 946,577 tokens | Smaller than the brief's "few million"; still needs retrieval |
| Sections after includes are resolved | 4,430; median 130 tokens | A section is the natural chunk |
| Sections over 256 tokens / over 450 tokens | 1,162 / 443 | MiniLM (256) would truncate 26% of them |
| Chunks at a 450-token cap | about 5,100 | Small enough for an exact vector scan |
| Embedding speed, bge-base / bge-small | 5.4 / 15.4 chunks per second | Full corpus: about 16 min / 5.6 min. **Must ship as seed data** |
| Query embedding, bge-base / bge-small, p50 | 20 ms / 6.5 ms | Either is fine at query time |
| Exact scan over 6,000 / 60,000 vectors of 768 | 37 ms / 400 ms | No vector index needed now; needed at 10x |
| `websearch_to_tsquery` on a natural question | Requires every word; missed the right text | Keyword query must use OR and rank |
| Postgres parser on names | `max_connections` splits into `max` + `connect`; `log.retention.ms` stays one token | Names need their own handling, in both directions |
| Full clone / shallow clone | 386 MB / 33 MB in 15 s | Shallow fetch of one commit |
| MySQL connection limits | Written as `\|mysql_connections_per_<4G\|`; the value 75 is only in `includes/platform-variables.rst` | Variables must be resolved, or Claude never sees the number |
| 14 `advanced-params.rst` pages | One `include` line each; text is in `includes/` | Includes must be resolved, or parameters lose their product name |

The upstream repository is marked "Former Aiven Documentation". Answers describe the docs
as of January 2024, and the README says so.

## 4. Approaches considered

**Retrieval**

| Approach | Trade-off | Verdict |
|---|---|---|
| A. Vectors only | Simplest; weak on exact names and codes | Kept as the evaluation baseline |
| B. Vectors + Postgres full text, merged by rank (RRF) | Handles meaning and exact terms; no new service | **Chosen by Daniel** |
| C. B + local cross-encoder reranker | May rank better; larger image, slower search | Built as an experiment; adopted only if it passes the rule in section 9 |

**First run**

| Approach | Trade-off | Verdict |
|---|---|---|
| Embed on first run | Nothing to ship; about 16 minutes on CPU | Rejected: breaks the 10-minute limit |
| Ship a database dump | Fastest; skips our own ingest code, so the demo proves less | Rejected |
| Ship vectors keyed by content hash; run the normal ingest | About 8 MB in git; same code path for seeded and new documents | **Chosen** |

## 5. What gets built

1. **MCP server over stdio** with `ingest`, `search`, `list_sources` and `get_source`.
2. **Ingestion** of text, files, folders and URLs (RST, Markdown, HTML, plain text, text PDFs).
3. **Hybrid search** that returns passages with file path, heading path and scores.
4. **Seeded embeddings**, so the first run computes none for the Aiven docs.
   **A per-file checklist** proves that all 845 files were digested (see 02).
5. **Inspection from the command line**: `rag verify`, `rag traces`, `rag trace <id>`.
6. **Evaluation**: 50 golden questions, 100 held-out, an answer judge, reports per commit.

## 6. Running shape

| Container | Lifetime | Job |
|---|---|---|
| `postgres` | Always | `pgvector/pgvector:pg16`, data in a named volume |
| `docs` | One-shot | Shallow-fetch `aiven/devportal` at the pinned commit into a volume; skip if present |
| `setup` | One-shot | Migrate the schema, then run the normal ingest over the docs volume |
| `app` | Always | Keeps the server image ready. Each Claude Code session starts its own MCP process in it: `docker exec -i aiven-rag-app rag mcp` |

The clone happens in a container, not only in the Makefile, so a reviewer needs Docker and
nothing else: no git, make or Python. `make up` is a shortcut for the same command.

## 7. S.O.L.I.D, concretely

| Principle | How it shows up here | What checks it |
|---|---|---|
| Single responsibility | One use case per class; parsing, chunking, embedding and storing are separate | 400-line file limit; review |
| Open/closed | A new format is a new `DocumentParser`; a new ranking signal is a new `Retriever`. Existing classes do not change | Contract tests run against every implementation |
| Liskov | Every implementation of a port passes the same contract tests | `tests/contract/` |
| Interface segregation | `SourceReader` and `SourceWriter` are separate; search cannot write sources | mypy strict |
| Dependency inversion | `application` sees ports only; `entrypoints` is the one place that wires | import-linter |

Guard rails carried over from the previous project: mypy strict, no file over 400 lines,
at least 70% of the code lines are tests, tests written first, no padding tests.

## 8. Evaluation in brief

Full rules in [10](../../design/10-evaluation-and-verification.md).

- **Golden set (50)** is for tuning: 45 answerable, 5 the docs do not answer.
- **Held-out set (100)** is for proof: 90 answerable, 10 not. It is written by separate agents
  that see only the docs, on pages the golden set does not use, after the build is frozen.
- **The first held-out score is recorded once and never overwritten.**
- **Retrieval scoring needs no LLM**: does a returned passage contain the evidence quote?
- **Answer scoring** uses a judge that lists facts; code computes the score.

## 9. Acceptance

| Check | Target (proposed; none measured yet) |
|---|---|
| Files digested: scanned = accounted for, none pending or failed | 845 of 845 |
| Text left outside every chunk, headings aside | 0 characters |
| Golden, evidence in the top 8 | ≥ 0.90 |
| Golden, mean reciprocal rank | ≥ 0.70 |
| Held-out first pass vs. golden, evidence in the top 8 | Gap ≤ 0.10 |
| Answers scored correct by the judge (score ≥ 0.9) | ≥ 0.90 of answerable questions |
| Unanswerable questions the answer declines | ≥ 0.80 |
| Search time, p95, 4 CPUs | ≤ 500 ms |
| Clean clone to first answer, images not cached | ≤ 10 min, on Intel and on Apple silicon |
| Reviewer-style documents (one MD, one HTML, one PDF, not Aiven) | All test questions find their evidence |

**Reranker rule:** adopt it only if it fixes at least 4 more golden questions than it breaks,
measured as evidence in the top 5, and p95 search time stays under 1 second.
With 45 questions, a smaller gain cannot be told apart from noise.

If a target is missed, the report says so and the README repeats it.

## 10. Assignment coverage

Every sentence of the assignment, how it is met and how that is proven:
[`docs/requirements-coverage.md`](../../requirements-coverage.md).

## 11. Build order

Each step ends with something that runs. After step 5 there is a submission that meets the brief.

| # | Step | Done when |
|---|---|---|
| 1 | Repository skeleton, guard rails, compose, schema | `docker compose up` gives a healthy, empty app |
| 2 | Parsers and chunker | All 845 files parse; every chunk is within the token cap |
| 3 | Embedder, seed file, ingest with its checklist | 845 of 845 files accounted for; 0 embeddings computed; a second run changes nothing |
| 4 | Search: vector, keyword, fusion, traces | Integration tests pass on real Postgres |
| 5 | MCP server and a first complete README | Claude Code and Claude Desktop answer a question by following the README |
| 6 | Golden set, retrieval evaluation, experiments | Baseline report committed; chunking, model and reranker decided by numbers |
| 7 | Answer judge, through the Claude CLI | Golden answers scored |
| 8 | Final README with assumptions and limits; demo script; rehearsal | Timed run from an empty Docker cache |
| 9 | Freeze, write the held-out set, run it once | First-pass score committed, whatever it is |

If time runs out, cut the reranker experiment first, then the answer judge. Never cut the final README
and rehearsal or the held-out retrieval score.

## 12. Known limits, accepted

- Scanned PDFs and images are not read.
- Pages that need JavaScript to render cannot be ingested by URL.
- English only: both the model and the keyword index.
- Postgres ranking is not BM25; it ignores how rare a word is across the corpus.
- One server process embeds on CPU: a very large new document takes minutes.
- The server finds passages; it does not write answers. Claude does that.
- It cannot see the host's files outside `./inbox`. The error tells Claude to copy the file there.

## 13. Calls made on Daniel's behalf

| Call | Reason | Cost if wrong |
|---|---|---|
| Golden set, prompts and eval reports are files, not tables | They are versioned with the commit they scored; the brief says build simple. Differs from the previous project | Non-developers need a commit to add a question |
| A fourth tool, `get_source` | It lets Claude read around a passage | One extra tool |
| PDF and HTML support | The reviewers will bring documents; the format is unknown | Two small dependencies |
| A GitHub repository URL is refused with an explanation; a link to one file works | Fetching whole repositories is a different feature; Aiven's docs are already loaded | A reviewer who tries another repository gets an explanation, not an ingest |
| Repository files outside `docs/` (templates, contributing guide) are ingested too | The brief says the whole repo | A little noise in results; measured by the golden set |
