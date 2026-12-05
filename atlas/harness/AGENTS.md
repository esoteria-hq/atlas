# atlas/harness/: the agent loop

The rules every change to the agent loop keeps, a checklist for changing what a run's prompt
says, then a map: one line per topic, naming the file that holds its detail. Read the rules before
you touch anything in `atlas/harness/`, and open the topic's file before you change that topic.

## Boundaries

- What the harness may import is held by import-linter's harness contracts (`pyproject.toml`) and
  `tests/harness/test_harness_imports_statically.py`.
- The pattern source is Hermes: `agent/AGENTS.md`, `agent/conversation_loop.py`,
  `agent/turn_tool_round.py`, `agent/interrupt_control.py`, `agent/context_compressor.py`.
- Task, approval and computer behaviour is defined by `docs/specs/2026-10-10-atlas-task-runtime.md`.
  The controlling action policy is `docs/specs/2026-10-15-requested-work-autonomy.md`
  (`docs/adr/2026-10-15-requests-authorize-ordinary-work.md`).

## What a run decides, and what it reads

- The run an action decision reads is the context's `run` (`store.run_kind.Run`, built from the
  task), never the task's trigger, toolset or parent read again. What the harness hands the
  decision: `docs/guides/harness/auto-review.md`.
- Which prompt a run reads is chosen in `build_system_prompt(kind=, surface=)`: the run's kind,
  `run_kind.RunKind`, says which prompt it reads where the surface doesn't, never a tool name.
  The user's chat on a model server reads the slim prompt (`frozen_prompt.prompt_size`), every
  other run the full one; a session built slim stores `+slim` in its prompt version, and what
  depends on the prompt it was built with reads that (`frozen_prompt.frozen_size`), never the
  provider saved now (`docs/adr/2026-12-04-a-chat-on-the-users-model-server-sends-a-slim-prompt.md`).
- What counts as progress, honest waiting or a tolerated failure is each tool's own declaration
  (`registry.in_a_run`, `makes_progress`; `docs/guides/tools/tool-declaration.md`), as is what
  `speaking` reads of a call (`speaks`, `keeps_records`) and what a task waits on after a call that
  ended the run (`registry.waits_on`). No check holds this, and some places still decide by a
  tool's name: `loop_guards.py`'s repeat guard and page checks name `WaitForPage`, and its honest
  waiting counts a name ending `_get_result` or `_poll` (`_POLLER_SUFFIXES`); the delegation
  nudge doesn't count a round of only `TodoWrite` and Subagent calls (`after_step._BOOKKEEPING`);
  and `comeback_news` counts a call named `Read…` or `WebFetch` as a read.
- Save, then act: the model's reply, its function calls included, is saved before any of them
  runs, and each result right after its tool ran, so a crash or resume never repeats a send.
- Configured/loaded credential values remain private to trusted transports. `text_security.redact`
  scrubs model-bound history, arguments, instructions, task notes and tool results; intended
  provider authentication stays unchanged (coverage and limits:
  `docs/adr/2026-10-17-credentials-stay-in-trusted-transports.md`).

## What a request holds

- What a session sends is held by `tests/harness/test_session_context.py` and
  `tests/harness/test_each_request_grows.py`; how: `docs/guides/harness/frozen-prompt.md` and
  `docs/guides/harness/compression.md`.
- Every reader of a message takes its `api_content` when set, else `content`.

## Model calls

- Whoever makes a model call records it with `atlas.store.usage.record_usage(..., task=...,
  call_id=reply.call_id)`; no check fails a call that records nothing.
- Nothing branches on a `ModelError`'s message: callers read `status`, `retryable` and
  `retry_after`. `tests/harness/test_model_error_words.py` holds its wording.
- With the model off, words said over Atlas's window work only two ways: a say phrase said
  exactly, matched on the desktop (`desktop/src/renderer/app/shell/heard.ts`), and a lit card's
  plain words, read without the model (`app_act_reading.read`: `_PLAIN`, "approve", "send it",
  "yes", "not now", "dismiss", "next" and their kin, and the card's own `yes_word`). Everything
  else (loose words for a phrase, a revise, a value) is one model side call; a failed call reads
  as `none`, and the words go to a chat run, which is held until the model works. Add no other
  offline matching. No check.

## Changing what a run's prompt says

In order. Each step ends in what fails when it is skipped, or "No check."

1. Find the prompt the run reads (`docs/guides/harness/prompts.md`): the user's chat, a routine's
   run, a brief, an Open item's check and a Wake-up read v2's chat prompt (`chat_instructions.py`,
   words in `chat_sections.py`); Compose `compose_instructions.py`; the Coordinator
   `coordinator_prompt.py`; the Rolodex reading `background_prompts.py`, its own sections in
   `rolodex_prompt.py`; the tidy-up `background_prompts.py`; the financial run
   (`surface="financial"`) `financial_prompt.py` with its run section from
   `background_run_text.financial_run` (`prompt._financial`); a card's discussion, a brief's
   discussion and first discovery the main instructions (`prompt.py`, words in `prompt_text.py`;
   `docs/guides/harness/main-instructions.md`); a Subagent its type's prompt; the user's chat on
   a model server the slim prompt (`slim_chat_prompt.py`), whose rules on outside content and
   approvals are the full prompt's shared sentences, word for word
   (`tests/harness/test_own_model_prompt.py`). No check.
2. Record the change in its prompt's sources file (`atlas/harness/*_prompt_sources.md`):
   `scripts/check_changes.py` fails new words in a module a sources file names on its Prompt
   modules line when that file is untouched. Memory upkeep's `INSTRUCTIONS` and the main
   instructions are named on none: no check.
3. In the main instructions, a section or sentence that names a tool comes only with it:
   `test_sections_that_name_a_tool_appear_only_with_it` in `tests/harness/test_prompt.py` checks
   Where things go, People, companies and documents, the Rolodex, the LLM wiki, Skills and
   SearchPastChats, and `test_where_things_go_says_only_what_the_run_can_keep` and
   `test_what_the_user_says_about_someone_is_written_with_update_rolodex_where_offered` the tool
   sentences inside Where things go.
4. Mid-run, cards the user decided and Subagents that finished or wait go once as engine-owned
   `atlas_news` in the newest tool result's wrapper, as does a background command's news; a
   coding job's end goes the same way. A command's or coding job's news goes in the evidence of
   the next Task note instead when the run ended first and was woken for it. Where a new source's
   news goes is decided in code: read `docs/guides/harness/compression.md` first. No check.
5. Measure the prompt with `uv run atlas prompt [--surface <kind>] [--summary]`, which prints the
   system prompt and tools a kind of run sends and each section's size; measure a prompt with it
   instead of writing a renderer. No check.

## Map

Each topic's detail, moved from this guide unchanged. `rg -l '<name>' docs/guides/harness`, by a
module's name, finds its topic.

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

## Keeping this guide

Why a guide holds only rules and a map: `docs/adr/2026-11-14-a-guide-holds-rules-and-a-map.md`.
Where a guide's words go: the message `scripts/check_changes.py` gives a guide over its limit.
