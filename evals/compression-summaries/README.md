# Does compression keep what matters?

When a long chat is compressed, its older half becomes a summary. A sales summary that loses an
email address, a deal id, an amount, a date, the user's exact words ("don't send it") or an open
to-do makes Atlas wrong later. This eval compresses six made-up long sessions (`cases.py`: an email
thread, CRM records, a Subagent batch, a long research task, a routine, a chat with corrections)
with a real model through Atlas's own `Compressor`, and checks each summary keeps its planted facts
word for word (`scoring.py`).

```
OPENAI_API_KEY=sk-... PYTHONPATH=. uv run python evals/compression-summaries/run.py
```

It runs the production model and a weaker one (`evals/runner.py`); `--model` picks one. One summary
call per case and model; no user data. Results land in `results/`. The scorer and the run itself are
tested on the fake OpenAI in `tests/evals/test_compression_summaries.py`.

Run it before and after a change to compression (the tidy pass, the summary prompt) and compare.
