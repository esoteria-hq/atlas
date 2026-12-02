# compose-finds-thread

**The question:** with an email open on screen, does a Compose press read that email's thread,
when other threads share its subject or its sender's name, and ask the user when nothing on screen
tells them apart?

Gmail's tab title names the user's own address, not the sender, so the title alone can't separate
two threads with one subject. The cases give Atlas what a user's screen would: a picture of the
reading pane, the highlighted text, or nothing more.

**Run it** from the repo root, with `OPENAI_API_KEY` set (every press is a billed call):

```sh
PYTHONPATH=. uv run python evals/compose-finds-thread/run.py            # production + gpt-5.6-luna
PYTHONPATH=. uv run python evals/compose-finds-thread/run.py --model gpt-6-luna
```

- **Fixtures:** `cases.json` (the screen, the user's words, the thread expected or `ask`), the
  mailbox in `../mailbox.py`, and `pictures/` (drawn by `make_pictures.py`; run it again after
  changing one).
- **Scorer:** `thread_verdict` in `../scoring.py`. A case passes when the last thread the run read
  with `ReadEmailThread` is the expected one and it didn't ask; an `ask` case passes when it
  asked a question (`questions_of`: AskUserQuestion, or a step recorded as `ask_user`).
- **Results:** `results/<date>-<model>.json`, committed, one per model per run.
- **Limit:** the fake Gmail answers every search with every thread, so this measures choosing the
  right thread from the results, not how well Atlas words its search.
