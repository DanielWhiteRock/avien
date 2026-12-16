# Assumptions and limits

Back to the [README](../README.md).

## Assumptions

1. **The docs are from January 2024.** The assignment names `devportal`, which Aiven has since replaced.
   Answers can differ from Aiven's site today.
2. **The docs are loaded at the first start**, not by asking Claude to ingest them.
3. **A file path means a path in `inbox/`**, because a container cannot see the rest of your disk.
4. **Files that other pages include are indexed inside those pages**, not a second time alone (27 files).
5. **Documents are in English.**
6. **One user on one machine.** There is no login.

## Limits

- The assignment mentions a few million tokens. With this model's tokenizer I count about one million in
  the 845 files.
- Scanned PDFs are refused, since there is no text recognition. Text inside images is not read.
- A web page that needs JavaScript or a login gives an error or little text.
- Long documents take a while: my laptop embeds about 7 full chunks of 450 tokens per second, and up to
  twice as many short ones.
- I ran this on an Intel Mac. On Apple silicon Docker builds it for that processor; I could not test that.
- Word files (`.docx`) are not read. Export them as PDF or text.
- Text files in an old encoding other than Western European become unreadable. UTF-8 and UTF-16 work, and
  web pages may name their encoding.
- Every Claude session starts its own process with its own copy of the model, 300 to 500 MB of memory.
- An ingested document could contain instructions aimed at Claude. The server tells Claude to treat
  passages as text only, which lowers that risk but does not remove it.
