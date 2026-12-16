# Evaluation and verification

Two separate questions, measured separately:

| | Question | Needs an LLM | Runs |
|---|---|---|---|
| **Retrieval** | Did the passage with the answer come back? | No | On every relevant change; seconds to minutes |
| **Answers** | Is the final answer right and supported? | Yes | Before a release |

When an answer is wrong, this split shows whether search or the model was at fault.

## The question sets

| | Golden | Held-out |
|---|---|---|
| Size | 50: 45 answerable, 5 not | 100: 90 answerable, 10 not |
| Purpose | Tune and compare | Check we did not overfit |
| Written | During the build | After the build is frozen |
| Written by | The building session; Daniel reviews 20 of them | Separate agents that see only the docs and the guidelines |
| Pages | A spread across products | Different pages; no golden page is reused |
| May be used to fix things | Yes | Not before the first score is recorded |

### A question

```json
{
  "id": "golden-012",
  "question": "How long does Aiven keep ... ?",
  "kind": "limit",
  "product": "postgresql",
  "answerable": true,
  "evidence": [
    {"uri": "docs/products/postgresql/...", "quote": "exact text from the page"}
  ],
  "key_facts": ["..."],
  "author": "..."
}
```

- `kind`: `parameter`, `limit`, `how_to`, `concept` or `cli`, matching the brief's "a configuration
  parameter, a limit, or a step in a how-to guide".
- Several `evidence` entries mean any one is enough: some facts appear on more than one page.
- A check confirms that every quote really is in its page. A question with a wrong quote is
  rejected before it can be scored.

### Writing rules

Kept in `evals/AUTHORING_GUIDELINES.md` and given to every author:

1. Ask what a user would ask, not a rephrased heading.
2. At least half of the questions must avoid the page's distinctive words.
3. The question must make sense without seeing the page, and name the product if it matters.
4. The evidence is the shortest passage that fully answers it.
5. Pages are drawn at random per product with a recorded seed, not picked by hand.

## Retrieval metrics

A question is **found at k** when one of the first k passages contains an evidence quote.

| Metric | Meaning |
|---|---|
| Evidence at 1, 3, 5, 8 | Share of questions found at k. **At 8 is the headline**: it is what Claude receives |
| Page at 8 | Right page, even if the wrong passage. A gap to the line above points at chunking |
| MRR | How high the first right passage sits |
| p50, p95 | Search time |

Results are also split by `kind` and product.

### How much a difference means

Each golden question is worth 2.2 points. A score of 0.90 on 45 questions has a 95% interval of
roughly 0.78 to 0.96. So:

- Reports show the interval next to the score.
- Two configurations are compared question by question: how many did the change fix, and how many
  did it break? Decisions use that count, not the difference between two averages.

## Where each evaluation runs

| Evaluation | Runs | Reaches the data through |
|---|---|---|
| Retrieval | In the `app` container: `make eval` | Postgres directly |
| Answers | On the host, where Claude Code is installed and logged in: `make eval-answers` | Our MCP server, through `docker exec`, as reviewers do |

## Answer judging

The engine is Claude Code in print mode with our MCP server, which is exactly what reviewers will
run. The judge is a stronger model that did not write the answer.

| | |
|---|---|
| Input | Question, key facts, evidence, answer, the passages it cites |
| Output | Per key fact: stated, missing or contradicted. Plus each claim the passages do not support |
| Score | `2·stated / (2·stated + missing + 2·contradicted + unsupported)`, computed in code |
| Correct | Score at or above `JUDGE_CORRECT_FROM` (0.9) |
| Unanswerable | Correct when the answer says the docs do not cover it and invents nothing |
| Recorded | Findings, latency, input and output tokens |

A contradicted fact counts twice: the right fact is absent and a wrong one is present. A failed judge
call is reported as failed, never as correct.

**Does the judge notice wrong answers?** `scripts/check_judge.py` gave it ten that were wrong on purpose. A
score below 0.9 counts as noticed. Output of 2026-12-16:

| Question | What was wrong | Score |
|---|---|---|
| group-1-01 | Vague | 0.00 |
| group-1-02 | Wrong number | 0.00 |
| group-1-03 | Wrong kind | 0.00 |
| group-1-04 | One fact left out | 0.80 |
| group-1-05 | The opposite | 0.00 |
| group-1-06 | The opposite | 0.00 |
| group-1-07 | Wrong format | 0.40 |
| group-1-08 | Invented detail added | 0.50 |
| group-1-09 | Says that it does not know | 0.00 |
| group-1-10 | Invented answer | 0.00 |

**Can the judge be trusted?** Daniel scores 15 golden answers without seeing the judge's verdicts. The
report shows the agreement.

## The tuning loop, golden set only

```mermaid
flowchart TD
    C[Change] --> R[Retrieval evaluation on golden]
    R --> Q{Better by question count?}
    Q -->|no| X[Revert, note it in the decisions log]
    Q -->|yes| K[Keep, commit with its report]
    R --> F[Read each question not found]
    F --> W{Why?}
    W -->|bad label| L[Fix the label, record why]
    W -->|parsing, chunking, ranking| T[Failing test for the general case]
    T --> C
```

A fix is always a general rule with a test, never a special case for one question.

## The gate: groups of 10 new questions

The rules below were written before the first group was scored.

1. Fresh agents write each group from pages drawn by seed. They see neither the code nor the golden
   questions. Golden pages are excluded. A group has 9 answerable questions and 1 unanswerable.
2. Claude answers through the MCP server, and the judge scores each answer. A group **passes** when its
   mean score is above 0.9. A failed call counts as 0.
3. Every answer below 0.9 is traced to its cause: search, the text Claude was given, the answer, the
   question itself, or the judge. A fix is a general rule with a test.
4. After a change the next group is a **new** one. A group whose failures we have read can show that a fix
   works, but no longer that the system is good. The retrieval score on golden must not drop.
5. We stop when two new groups in a row pass without a change in between.
6. Every group and every score is reported, including the failed ones.

Two groups are 20 questions, which is a small sample. The 100 held-out questions stay for the end.

## The overfitting check

```mermaid
flowchart TD
    A[Freeze: tag the commit] --> B[Blind agents write 100 questions]
    B --> C[Validate quotes; check no golden page is reused]
    C --> D[Commit the questions before running them]
    D --> E[Run once]
    E --> F[Append to first_pass.jsonl, never edited]
    F --> G{Within 0.10 of golden?}
    G -->|yes| H[Report both scores]
    G -->|no| I[Report both scores and the cause]
    H --> J[Fix what we learned, rerun as after_fix]
    I --> J
```

- Committing the questions before the run lets anyone verify the order from git history.
- After we fix something because of a held-out question, the set is no longer unseen. Later scores
  are labelled `after_fix`. Only the first pass is evidence about new questions.
- If a held-out label is simply wrong, the first pass stays as recorded and the correction is listed
  beside it.

**What this does not prove.** Both sets are written by language models from the same docs, so they may
share blind spots that real users do not have.

## Documents that are not Aiven's

The reviewers will bring their own. A quality test ingests one Markdown page, one HTML page and one
PDF from unrelated projects and checks that questions about them find their evidence.

## Reports

`eval_reports/<UTC time>-<commit>-<retrieval|answers>-<set>.json`. Each records the commit (with
`-dirty` if files had changed), the full search configuration, scores, intervals and, for every
question, the passages returned and the answer. Traces live only in the database that made them, so a
report carries all it needs to be read on another machine.

`make eval-summary` rebuilds `eval_reports/SUMMARY.md`, which GitHub renders:

```
Golden   evidence@8  x.xx  [low - high]      Held-out first pass  x.xx      alert: off
By commit:  a1b2c3  d4e5f6  ...
Questions not found, each with the expected quote and what came back instead
```

## Test layers

| Layer | Covers | Needs |
|---|---|---|
| Unit | Parsers, chunk rules, fusion, metrics, score | Nothing |
| Property | Offsets always match; no chunk over the cap; no text lost | Nothing |
| Contract | Every implementation of each port | Docker for the Postgres ones |
| Integration | Ingest, search, MCP over real stdio, interrupted ingest | Docker |
| Quality | Seed covers the corpus; golden threshold; other people's documents | Docker and the model |

`make check` runs all of them with lint, types, layers and limits.
