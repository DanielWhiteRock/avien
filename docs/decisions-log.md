# Decisions log

Newest last. Each entry: the decision, why, and the cost if it is wrong.

## 2026-12-16 — Design

Decided by Daniel:

- Ship embeddings as seed data so reviewers do not re-embed the docs.
- Fetch Aiven's docs repository automatically at startup.
- 50 golden questions, plus 100 held-out questions after the build to check overfitting.
- A chat UI that shows the source document, evaluations, logs and traces.
- Follow the previous project's way of working: design documents first, S.O.L.I.D, typed interfaces.
- Vectors plus Postgres keyword search; reranker only if it earns its place.
- bge-base-en-v1.5 for embeddings, Sonnet 5.5 for chat, Opus 5.5 as the judge.

Decided by the agent:

- The clone runs in a container, and `make` only wraps it. Why: the brief promises reviewers only Docker.
  Cost if wrong: none.
- The seed file is keyed by the hash of the embedded text, not shipped as a database dump. Why: the first
  run then exercises the real ingest path. Cost if wrong: setup is slower than restoring a dump.
- No vector index. Why: an exact scan took 37 ms for 6,000 vectors. Cost if wrong: one migration.
- Keyword search matches any word. Why: Postgres's question parser requires all words and missed a correct
  passage in a test. Cost if wrong: more noise among the candidates; the evaluation will show it.
- Evidence quotes, not chunk ids, label the golden set. Why: labels survive chunking changes. Cost if
  wrong: facts stated on several pages need several quotes.
- Golden set, prompts and reports are files, not tables as in the previous project. Why: they are
  versioned with the commit they scored. Cost if wrong: adding a question needs a commit.

After Daniel asked how we know everything was digested:

- `ingest_files` lists every file before work starts and records one outcome each; it doubles as the queue,
  with one worker. Why: counts of what was processed cannot show what was missed. Cost if wrong: one table.
- Text outside every chunk is measured per file. Why: a file can count as indexed after losing a table.
  Cost if wrong: some noise to silence in the check.

After an independent review of the design:

- Variables such as `|mysql_connections_per_<4G|` are resolved in the stored text. Why: the number is only
  in an include file, so Claude would never see it. Cost if wrong: none.
- `search` returns chunk ids and offsets. Why: `get_source` could not be used without them.
- Names are indexed whole and split. Why: Postgres splits `max_connections` but keeps `log.retention.ms`
  whole. Cost if wrong: a slightly larger index.
- Answer evaluation runs on the host through `docker exec`. Why: Claude Code is not in the container.
- Reports contain the returned passages. Why: traces do not travel with git.
- A complete README comes at step 5, not step 9. Why: a submission must exist early.

Decided by Daniel, later the same day:

- No web UI. The server is used as an MCP server in Claude Code, like the reviewers will. This replaces
  the earlier decision to build a chat UI, and with it the Sonnet chat and the API key.

After checking every sentence of the assignment:

- The path error gives the inbox's host path, so Claude Code can copy a file there itself. Why: reviewers
  will name files anywhere on their disk, and the container cannot see them. Cost if wrong: one extra step.
- `rag setup --no-seed` exists. Why: the brief asks for embeddings made by a model in the container; this
  lets anyone check that the seed file is only a cache. Cost if wrong: none.
- Known errors are raised as the SDK's `ToolError`. Why: tested; other exceptions reach Claude as a generic
  message. Cost if wrong: none.
- GitHub repository URLs are refused with an explanation. Cost if wrong: a reviewer expected it to work.

## 2026-12-16 — Build

- Daniel reviews 20 of the 50 golden questions; reports state that number. No deadline pressure, so nothing
  is cut from the plan.
- Built task by task in one session, with one fresh review of the whole at the end. Why: the tasks share
  interfaces closely. Cost if wrong: a mistake may be found later than with a review per task.
- Measured on the real docs: 845 files become 4,351 chunks (median 122 tokens, longest 450), and no visible
  character is lost. 817 files are pages, 27 are merged into the pages that include them, 1 is an empty
  template. The plan had guessed 828, 17 and about 5,100 chunks.
- Folder names such as `clickhouse` are added to the text the model reads when the headings do not name the
  product. Why: ClickHouse's parameter page is only titled "List of advanced parameters". Cost if wrong: a
  few wasted words per chunk.

## 2026-12-16 — Links in citations

- A source links to the file on GitHub at the indexed commit, not to Aiven's site. Why: we checked seven
  links to the site; two were gone, and the others show newer docs than the ones Claude read. Cost if
  wrong: reviewers see reStructuredText rendered by GitHub instead of the polished page.

## 2026-12-16 — What the golden set changed

Results and rules are in `design/09-technology-and-tradeoffs.md`.

- **bge-small replaces bge-base**, which we had agreed on first. Why: the rule said so, and it found one
  question more. Cost if wrong: one new seed file and one changed column.
- **Keyword search weighs words by rarity, and counts 0.3 in the fusion.** Cost if wrong: one number.
- **Identifier search stays although the rule said to remove it.** Why: it finds bare names that the golden
  set does not contain. Cost if wrong: one more query of about 2 ms per search.
- **No reranker.** Cost if wrong: the port for one exists.
- golden-011 got a second evidence page, because that page gives the same answer. This raised the score by
  one question.

## 2026-12-16 — Whole answers

- Daniel set the gate: new groups of 10 questions, not duplicates of golden, until two groups in a row score
  above 0.9. Groups 1 and 2 both scored 1.00 at the first attempt, so nothing was tuned between them.
- A perfect score can also mean a lenient judge, so it was given 10 wrong answers. It scored all of them
  below 0.9 (`scripts/check_judge.py`). Cost if wrong: the score says little.
- The first trial found a fault in the evaluation, not in the search: the judge was not shown the headings
  that Claude gets, and called a true claim unsupported. Fixed before the first group.
- Groups 3 and 4 are written but not used. They are for the next change to the search.

## 2026-12-16 — Reranker, measured again

- Daniel asked why there is none. The first measurement was on a setup that we no longer ship, so it was
  repeated on the current one. It still finds no additional passage and stays out. Cost if wrong: one class
  behind an existing port.

## 2026-12-16 — The independent review

A fresh agent read everything and tried it with its own documents. It found no critical fault, and five
ways in which a document that people bring could lose text or be mixed up without a warning. All are fixed,
each with a test that failed first:

- Web pages with several articles, with warnings in `<aside>`, or wrapped in a form lost text.
- Markdown between two rules was taken for front matter and deleted. Other front matter fields now stay.
- A heading that is the whole fact ("Alice: extension 4471") was not searchable. Cost if wrong: a few
  short chunks; the docs got one of them.
- "Ingest README.md" took Aiven's file. A short name now only means the inbox. Cost if wrong: a docs page
  needs its full path.
- `Notes.md` and `notes.md` became two sources.

The index now has 4,336 chunks; earlier entries name older counts. The golden score did not change: 42 of
45. Not fixed, and listed as limits: old non-Western encodings and Word files.

## 2026-12-16 — The held-out set, asked once

- Frozen at tag `freeze-1`; the questions were committed before they were asked. Search found 83 of 90, golden
  42 of 45: a difference of one point, so tuning on golden did not mislead us.
- Answers scored 0.92 on average. Every expected fact was stated. All lost points are details that the docs do
  not state. In groups 1 and 2 this never happened, which shows how little 20 questions can tell.
- The run stopped after 80 answers at the 5-hour limit of the Claude plan, and continued with the other 20
  after the reset. No finished answer was asked again.
- One thing was changed because of these results: the instruction that the server gives to Claude. It only
  spoke of gaps, not of extra tips around a right answer. Groups 3 and 4 were asked before and after: answers
  with undocumented details went from 6 of 20 to 2, the mean from 0.93 to 0.96. One answer left out a fact
  that it had given before. Search is unchanged since the freeze. Cost if wrong: somewhat shorter answers.
