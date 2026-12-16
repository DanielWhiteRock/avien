# Technology selection and trade-offs

Measured numbers come from section 3 of the spec.

## Main decisions

| Decision | Alternatives | Why this | What we give up |
|---|---|---|---|
| bge-small-en-v1.5 (384) | bge-base; MiniLM; nomic-embed-text | Found 41 of 45 golden questions, bge-base 40. 133 MB instead of 436, and 2.6 times faster to index. MiniLM's 256-token input would cut 26% of sections | A larger model may do better on questions we did not ask |
| ONNX Runtime | PyTorch; Ollama container | One small library, runs on Intel and ARM | We own pooling and normalisation, so we test them against a reference |
| One chunk per section, 450-token cap | Fixed windows; whole pages; LLM-made chunks | Half of the sections are under 130 tokens and already cover one topic | Small chunks can lack context; the heading prefix and `get_source` compensate |
| Heading path added to embedded text | Body only; LLM-written context per chunk | Free and deterministic. Tells Kafka's `ip_filter` from MySQL's | Repeated words make sections of one page look alike |
| Includes resolved into pages | Index each file as it is | Parameter text has no product name on its own | Our own RST parser to maintain |
| Hybrid search with rank fusion | Vectors only; weighted scores | Exact names and paraphrases both occur; ranks need no calibration | Ignores how strongly each retriever matched |
| Postgres full text with OR | BM25 extension; a search engine | Nothing to add | We weigh words by rarity in SQL, which costs a few milliseconds |
| Exact vector scan | HNSW; IVFFlat | Perfect recall, under 20 ms | Must change at about 10x |
| Seed vectors by content hash | Database dump; embed on first run | The first run proves the real ingest path; a stale seed cannot be wrong, only slow | 3.5 MB binary in git, rewritten when chunking changes |
| A checklist table as the ingest queue, one worker | Message broker; plain loop; worker pool | Proves completeness and resumes after a kill. Seeded vectors leave little slow work to spread | New documents are embedded one at a time |
| Clone the docs in a container | Bundle the text; clone with make | Reviewers need only Docker; always the true upstream text | First start needs network and GitHub |
| `docker exec` into a running container | `docker run` per session; HTTP bridge | Fast start, simple config | A model copy in memory per Claude session |
| No web UI | Chat page with its own LLM | The reviewers test through Claude Code; effort goes to retrieval | Traces and reports are read in a terminal or on GitHub |
| Files reach the server through `./inbox` | Mount the home folder | The server, and so a hostile document, can never reach private files | One extra copy, which Claude Code does itself |
| Evaluation finds evidence quotes, not chunk ids | Label chunk ids | Labels survive a change of chunking, so chunking can be compared | Answers worded two ways need several quotes |
| Psycopg and SQL | SQLAlchemy ORM | The queries are the core of the system and should be readable | More mapping code |

## Decisions the evaluation made

The rules were written before any result. Scores are evidence@8 on the 45 answerable golden questions.

| Question | Rule | Result | Decision |
|---|---|---|---|
| Is bge-base worth it? | Switch to small if it loses at most 1 question | Vectors only: small 41, base 40 | **Small** |
| Does keyword search help? | Keep hybrid only if it beats vector only | 33 at first, against 39 without it. After the fix below 42, against 41 | **Keep**, weight 0.3 |
| Does identifier search help? | Remove it if it fixes no golden question | Fixes none | **Kept against the rule**, see below |
| Is the reranker worth it? | At least 4 more questions, p95 under 1 second | None more on the shipped search, see below | **No** |
| Chunk cap 256 or 450? | The better one; on a tie, 450 | 41 and 41 | **450** |

The reranker was first measured on an earlier setup (bge-base, vectors only), where it found 41 instead of
40. We repeated it on the search that ships, with the golden questions and the 18 answerable ones of groups
1 and 2, which nothing was tuned on:

| 63 questions | First | In the top 3 | In the top 8 | Added time (median) |
|---|---|---|---|---|
| As shipped | 38 | 52 | 60 | |
| MiniLM-L2 reorders the 8 passages | 44 | 51 | 60 | about 0.2 s |
| MiniLM-L6 reorders the 8 passages | 43 | 52 | 60 | about 0.4 s |
| MiniLM-L2 picks 8 of 20 | 43 | 47 | 57 | about 0.5 s |
| MiniLM-L6 picks 8 of 20 | 42 | 52 | 58 | about 1.4 s |

It puts six more answers first, and finds none that were missing. Claude reads all 8 passages and answered
all 20 questions of those groups correctly, so a better order has nothing to improve there. A client that
shows only the first result should add the small one; `Reranker` is the place for it. The times were taken
on a busy laptop.

What we learned on the way:

- **Keyword search made results worse at first.** Postgres ranks "service" like "savepoint". Weighing
  each word by its rarity, as BM25 does, took keyword search alone from 16 to 33 of 45.
- **Keyword search costs order.** MRR is 0.71 with it and 0.77 without. We accept that: Claude reads all 8
  passages, so being among them matters more than being first.
- **Why identifier search stays.** The golden questions are sentences. People also paste a bare name.
  Of 14 such names we tried, vectors with keywords miss two (`pg.idle_in_transaction_session_timeout`,
  `TopicAuthorizationFailedError`) and identifier search puts both first. A test now covers this.
- **20 pages were only a title and a marker** that the website replaces with links. They took places from
  real answers, so they are no longer indexed.
- **A similarity limit cannot tell "nearly on topic" from "answered".** Short queries with a good answer
  score as low as 0.54. `weak_match` is set at 0.5 and only flags questions about something else.

Differences of one or two questions are within chance for a set this small. We tried 12 variants on it, so
the golden score is optimistic. The held-out questions exist to measure by how much.

To repeat: `scripts/experiments.py` (retrievers and weights) and `scripts/compare_models.py` (models, chunk
size) and `scripts/compare_reranker.py`.
