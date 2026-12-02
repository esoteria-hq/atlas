# Does a chat get its name from its first message?

A chat is named by a background model call from the user's words (`atlas/harness/titles.py`).
When the words have no topic yet, the model answers a placeholder and the chat stays unnamed until
the user's next message. On 2026-11-07 "What's the time today, Athlete?" was taken for a greeting,
so its chat had no name until the second question.

This eval sends seventeen first messages (`cases.py`) through Atlas's own title call: ten questions
or requests, some casual or wrapped in a greeting, which must be named, and seven greetings,
thanks and tests, which must not. `scoring.py` reads each answer the way a session takes it.

```
DEEPSEEK_API_KEY=sk-... PYTHONPATH=. uv run python evals/chat-titles/run.py
```

It runs the production model and a weaker one (`evals/runner.py`); `--model` picks one. One tiny
call per case and model; no user data. Results land in `results/`. The scorer and the run are
tested on the fake OpenAI in `tests/evals/test_chat_titles.py`.

Run it before and after a change to the title prompt and compare.
