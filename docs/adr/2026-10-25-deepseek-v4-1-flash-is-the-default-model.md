# DeepSeek V4.1 Flash is the default model

Every call Atlas makes now runs on DeepSeek V4.1 Flash (`deepseek-flash`) through DeepSeek's
Responses API, in place of gpt-6-luna. That covers chat, Compose, routines, Subagents, titles,
picture looks, compression summaries, memory reviews and side calls. It is still one model for
everything (`config/models.yaml`, `llm.model`), on the terms of
`2026-10-24-models-run-on-any-responses-api.md`.

## Why

- **More accurate.** In a 17-task side-by-side on the real app (2026-10-24) DeepSeek was better on
  10 tasks and tied on 6. Luna got a commission calculation wrong and refused to save contacts it
  could save.
- **Faster.** DeepSeek was about 15% faster overall.
- **Better recall in long chats.** In a 100-file, 680K-token chat (2026-10-25) both models
  answered an 11-question quiz fully. DeepSeek answered in 32 s from notes it kept as it read;
  Luna needed 4 minutes of searching.
- **Cost.**

  | Run | DeepSeek | Luna |
  |---|---|---|
  | 17 tasks, off-peak | $0.36 | about $0.40 |
  | 17 tasks, weekday peak | about $0.73 | about $0.40 |
  | 680K-token chat, off-peak | $0.24, 97% of input from cache | not measured |

## Its own settings

- **Compression.** It compresses a chat at 600K tokens rather than 250K, because its price is flat
  to its 1M window, where Luna's doubles past 272K.
- **Effort.** Its efforts are Luna's except picture looks, which run at `low`: its nearest to
  Luna's `medium` is `high`, which made picture looks cost six times Luna's.
- **Errors.** Its busy errors are retried six times over about 2.5 minutes.

## What the developer accepted

- **Data goes to China.** DeepSeek is a Chinese company, so users' conversations, CRM data and
  files go to it. The developer chose this knowingly on 2026-10-25.
- **The model can change underneath.** `deepseek-flash` is DeepSeek's moving name for its
  current Flash build (V4.1-Flash-1017 at the switch): an upgrade reaches Atlas without a change
  here. `scripts/probe_model.py` re-checks what Atlas relies on.
- **Trusted notes lose their rank.** DeepSeek reads Atlas's developer messages (trusted notes) as
  user messages.

## Rolling back

Set `llm.model` back to `gpt-6-luna` and deploy. `OPENAI_API_KEY` stays on the server for this.
A chat switched either way carries on (see the Model API ADR).
