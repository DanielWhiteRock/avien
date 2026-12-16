# How the questions are written

1. **Draw, do not pick.** `scripts/sample_pages.py` draws pages and sections with a recorded seed
   (`golden_pages.json`). A drawn section may be skipped only if it states nothing that can be asked
   about, such as a list of links.
2. **Ask like a person who has the problem**, not like the page. Use the exact name of a setting only
   when a person would know it.
3. **One question, one answer** that the section states. Nothing that needs today's date or a login.
4. **Quote the evidence** exactly: the shortest passage that proves the answer. If another page states the
   same answer, add its quote too. `tests/quality/test_question_sets.py` checks every quote.
5. **Key facts** are what a correct answer must contain, and nothing more.
6. **Unanswerable questions** sound as if the docs should cover them. Search the docs for the words and
   read the nearest pages before you call one unanswerable.
7. **Never change a question because the search missed it.** Change it only if it is wrong, and write
   the reason below.

## Corrections

| Question | Change | Why |
|---|---|---|
| golden-011 | Second evidence page added | `enable-oidc.rst` names the same setting and what it does |

The golden questions were written in the build session by the agent that built the search, from 59 drawn
sections, of which 44 are used; one of them gives two questions. That is a bias the held-out set is there to check: fresh
agents that have seen none of this write it.

## The groups and the held-out set

Fresh agents wrote them from drawn pages, with rules 2 to 6 above and without access to the code, the
golden questions or any report. `scripts/import_questions.py` then moved evidence from `includes/` to the
pages that show it. Before any of the held-out questions was asked, three were replaced (044, 058, 088)
because their evidence was also golden evidence.
