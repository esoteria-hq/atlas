# Models run on any Responses API

Atlas can run on a model another company serves, not only OpenAI's, as long as that company's API
speaks the Responses API: `config/models.yaml` names each model's API under `llm.apis`
(`openai`, `kimi` or `deepseek`), and switching models is changing `llm.model` and restarting the engine.
This amends `2026-10-09-openai-responses-api-only.md`: still one API shape and one transport,
no longer one company.

Kimi K3.1 Pro was the first: gpt-6-luna's accuracy was too low, and Kimi's own Responses
endpoint takes the same history, tools, strict JSON schemas and prompt cache key. Writing a
Chat Completions transport (which OpenRouter and most open-model hosts speak) was the other
option; it would be a second transport to keep in step for every change, so it waits until a
model we want is served only that way.

What differs is kept in `atlas/harness/model_apis.py`, not branched on through the code: Kimi
returns its reasoning as plain text rather than encrypted, so the transport resends that text
whole (Kimi requires its reasoning back with the reply) instead of only the encrypted content;
it writes no reasoning summaries to ask for, so the step line shows the first sentence of its
reasoning; it takes only `low`, `high` and `max` efforts, mapped from Atlas's; it refuses
`tool_choice: "none"`, so a wrap-up call that may call no tool goes without tools; its key is
`MOONSHOT_API_KEY`. Reasoning is still resent only to the model that wrote it, so a session
switched between models carries on with the text and tool calls alone, except on an API that
refuses calls without its own reasoning before them (DeepSeek, below).

DeepSeek V4.1 Flash came next, on the same terms: DeepSeek serves a Responses API at
`https://api.deepseek.com` (key `DEEPSEEK_API_KEY`). Its reasoning streams as `reasoning_text`
content rather than summaries, shown and resent the same way; its efforts are `none` (no thinking),
`low`, `high` and `max`; it takes `tool_choice: "none"`; and it ignores `prompt_cache_key`,
caching by prefix on its own.

Reading all of DeepSeek's docs and probing its API on 2026-10-25 (`scripts/probe_model.py`) found
five more differences, each declared on its Model API:
- **Reasoning before calls.** In thinking mode it refuses (HTTP 400) any function call sent back
  without a non-empty reasoning text before it. Calls another model made, from a chat or task
  switched mid-turn, go with a placeholder thought.
- **A `user` id.** It takes one and keeps each id's prompt cache and scheduling apart. Each
  profile sends a stable one-way hash of its name.
- **Time-of-day prices.** It bills off-peak at half its peak rates, so each call is priced at the
  time DeepSeek took it.
- **Out of credit.** It answers 402 when its account is empty. Any API's 402 is said plainly to
  the user, logged, and not retried; `atlas model-balance` reads what is left.
- **JSON schema.** It follows a `text.format` JSON schema though its docs list no `strict`
  flag. Every structured call already validates what comes back.

It also reads a `developer` message as a `user` message. Atlas's instructions still go as the
system prompt, so only its trusted notes lose their rank there.
