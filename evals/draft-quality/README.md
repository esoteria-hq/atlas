# draft-quality

**The question:** is what a Compose press writes only the text Tab would type — no lead-in, no
closing remark, no markdown, not wrapped in quotes — whole after a revision, and does it say what
the user asked for?

Old Atlas paid for each of these (ADR-608, ADR-759): Tab types the answer verbatim, so anything
said about the text lands in the user's email.

**Run it** from the repo root, with `OPENAI_API_KEY` set (every press is a billed call):

```sh
PYTHONPATH=. uv run python evals/draft-quality/run.py            # production + gpt-5.6-luna
```

- **Fixtures:** `cases.json`: one or more presses per case (the last is scored), and the words the
  answer must contain; the mailbox in `../mailbox.py`.
- **Scorer:** `draft_problems` in `../scoring.py`: every problem it finds is listed with the case.
- **Results:** `results/<date>-<model>.json`, committed, one per model per run.
