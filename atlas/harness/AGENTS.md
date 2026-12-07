# atlas/harness/: the agent loop

A map of this area's topic files.

## Map

- `docs/guides/harness/speaking.md`: how a run that talks through SendToUser speaks: what
  `speaking` sends and keeps private, carrying on a cut-off turn, the Status line, reactions,
  message addresses, the silence and undelivered-reply reminders, a card's wake and a hidden wake
  for news, coding jobs' cards on sent words, a card that holds the turn, unfinished files, a
  deck's stop; and how a Compose press talks, its prompt and its checked answer (`answer_filter`).
- `docs/guides/harness/prompts.md`: which prompt each run reads: the user's chat (v2's sections,
  per-turn blocks, routines and coding jobs in the Task note), Compose, routine runs, briefs and
  Open item checks, the Coordinator, Code changes, Skills guidance, Rules that always hold, quiet
  tracking, result cards and whose job an item is (`waiting_on`), sentences written once, the
  financial, Rolodex reading (with its spending cap), tidy-up and first discovery surfaces, and a
  chat's questions, research depth, answer length and initiative.
- `docs/guides/harness/main-instructions.md`: the main instructions' modules, the prompt version
  as a fingerprint and the rebuild it brings, "the user" and the ask tool, review across surfaces,
  the sections and which runs read them, a Subagent's prompt by its kind, tools named only with the
  tool, Atlas's own service left out, the Skills section's list and how it is cut, and the user's
  voice kept out of the prompt.
- `docs/guides/harness/frozen-prompt.md`: the frozen prompt and pinned tools, the session context,
  rebuilds and re-pinned tools, token trials, the reasoning's model, `atlas prompt`, pinned
  definitions, and each request's per-turn context: `api_content`, the time line, connected
  accounts, the cards-decided line, which turns wait on their cards, and a new message keeping a
  waiting card.
- `docs/guides/harness/compression.md`: the Task note written once, news on tool results
  (decided cards, Subagents, background commands, coding jobs, the guide reminder), what the
  note carries and its sizes, wrap-up calls, the trusted and evidence split, compression's
  trigger, summaries and loaded skills, pruning, saved results, a Subagent's report, and a decided card's `what_went`.
- `docs/guides/harness/request-scope.md`: credentials in model-bound text, `atlas_source` on
  results, verified source references, where task behaviour is defined, `request_scope.check` and
  Stacked execution, task authority and its fields, dismissed cards, the source-observation
  sequence, earlier requests and the cloud computer's early wake (`early_wake`), and hosted MCP
  connections (`custom_mcp`).
- `docs/guides/harness/agent.md`: the Agent's public face: `Agent(...)` and `after_run`,
  publishing `MEDIA:` files at a run's end, `Agent.run(...)` with `model_text`, pictures,
  `from_atlas` and `surface=`, queued runs, `Run.events` and its events, naming waiting chats at
  start, `request_guard`, and edit and regenerate.
- `docs/guides/harness/transport.md`: one history format and three transports (the Responses
  API's, the Messages API's for a user's own Anthropic or OpenRouter key, and generateContent's
  for their Gemini key), the model APIs
  (OpenAI, Kimi, DeepSeek), reasoning and its summaries, cache scopes, notes, structured output,
  model errors and their deadlines, stalls, output limits and words taken back, a model nobody can
  call, why a failed run failed (a Compose press never waits), and usage and pricing.
- `docs/guides/harness/traces.md`: run records, Traces of every model and tool call, their
  Langfuse copies, what they keep and for how long, desktop beats, run marks, Rerun and test sets.
- `docs/guides/harness/auto-review.md`: what the harness gives the action decision, and Auto
  Review's side call: its prompt, its input, the verdict, its time limit, model and traces.
- `docs/guides/harness/loop.md`: shape rules before a send and clean arguments, a tool that ends
  the run, saving before acting, tools run together, an allowance pause at a turn's top, waits on
  busy providers, the to-do reminder and the answer before a Connect card, Task to-do lists
  (`TodoWrite`), and the browser rules (numbered elements, one input per observation, stagnation,
  page dialogs, history compaction).
- `docs/guides/harness/stop.md`: what a Stop cuts and keeps, a restart yield, and corrections:
  when they are taken, a stuck call cut short, old stored history, and `prepare`.
- `docs/guides/harness/execution-quantum.md`: task costs, the execution quantum, the private
  checkpoint, the Check-in and Continue, provider retries and outages, loop guardrails
  (`loop_guards.py`), the web search cap, `OpenUrl`'s failure ceiling, and the main prompt's
  price, eligibility and CAPTCHA guidance.
- `docs/guides/harness/memory.md`: memory's blocks and the Rolodex's index in the session context,
  memory changes in the Task note, a Subagent's assignment and lookups, memory upkeep's pass and
  what it keeps, and the retired evidence-backed saving.
- `docs/guides/harness/pictures.md`: looking at a picture in a side call, and preparing pictures
  for the model.
- `docs/guides/harness/titles.md`: how sessions name themselves, and one-off tasks.
- `docs/guides/harness/routines.md`: reading a Compose press over Atlas's window
  (`read_app_act`) and revising a waiting card's draft (`revise_draft`), reading a routine, routine memory and monitoring, reusing completed chat work, brief
  workflows, and routines Atlas schedules itself and their Open items.
