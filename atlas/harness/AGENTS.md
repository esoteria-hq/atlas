# atlas/harness/: the agent loop

The rules every change to the agent loop keeps, a checklist for changing what a run's prompt
says, then a map: one line per topic, naming the file that holds its detail. Read the rules before
you touch anything in `atlas/harness/`, and open the topic's file before you change that topic.

## Boundaries

- The harness is a library: `serve` and `worker` both create runs from it. It knows nothing about
  HTTP, jobs, external services or the UI. Import-linter (`pyproject.toml`) fails a harness module
  with a static import of `atlas.api` ("Only the CLI imports the API") or `atlas.proactive`,
  `atlas.compose`, `atlas.voice`, `atlas.integrations`, `atlas.approvals`, `atlas.gateway`,
  `atlas.connections`, `atlas.devices` or `atlas.your_voice` ("The harness knows nothing about
  triggers, HTTP or external services"). A third-party library is not checked.
- The harness reaches `atlas.tools` only through `registry`: import-linter's "The harness reaches
  tools only through the registry" fails a harness module with a static import of any other
  module of `atlas.tools`; what the registry imports for it is not checked. It loads skill data
  only through the registry too: "The harness loads skill data only through the tool registry"
  fails a harness module's static import of `atlas.skills`. No rule sees a dynamic import
  (`importlib.import_module`).
- The pattern source is Hermes: `agent/AGENTS.md`, `agent/conversation_loop.py`,
  `agent/turn_tool_round.py`, `agent/interrupt_control.py`, `agent/context_compressor.py`.
- Task, approval and computer behaviour is defined by `docs/specs/2026-10-10-atlas-task-runtime.md`
  and `.scratch/cloud-computer-reliability/spec.md`. The controlling action policy is
  `docs/specs/2026-10-15-requested-work-autonomy.md`
  (`docs/adr/2026-10-15-requests-authorize-ordinary-work.md`).

## What a run decides, and what it reads

- The action decision is the tools', not the harness's
  (`docs/adr/2026-11-05-one-action-decision-answers-two-questions.md`): whether a call runs,
  waits on a card, is refused or asks is answered by `tools.action_decision` (`decide_call` before
  it runs, `decide_card` when its card is made), which dispatch asks; the harness decides none of
  it. The run a decision reads is the context's `run` (`store.run_kind.Run`, built from the task),
  never the task's trigger, toolset or parent read again. What the harness hands the decision:
  `docs/guides/harness/auto-review.md`.
- Which prompt a run reads is chosen in `build_system_prompt(kind=, surface=)`: the run's kind,
  `run_kind.RunKind`, says which prompt it reads where the surface doesn't, never a tool name.
  The user's chat on a model server reads the slim prompt (`frozen_prompt.prompt_size`), every
  other run the full one; a session built slim stores `+slim` in its prompt version, and what
  depends on the prompt it was built with reads that (`frozen_prompt.frozen_size`), never the
  provider saved now (`docs/adr/2026-12-04-a-chat-on-the-users-model-server-sends-a-slim-prompt.md`).
- What counts as progress, honest waiting or a tolerated failure is each tool's own declaration
  (`registry.in_a_run`, `makes_progress`; `docs/guides/tools/tool-declaration.md`), as is what
  `speaking` reads of a call (`speaks`, `keeps_records`) and what a task waits on after a call that
  ended the run (`registry.waits_on`). No check holds this, and two places still decide by a
  tool's name: the repeat guard doesn't count `WaitForPage` (`loop_guards.py:339`), and the
  delegation nudge doesn't count a round of only `TodoWrite` and Subagent calls (`loop.py:312`,
  `_BOOKKEEPING`).
- Save, then act: the model's reply, its function calls included, is saved before any of them
  runs, and each result right after its tool ran, so a crash or resume never repeats a send.
- The caller keeps a session to one run at a time; the harness doesn't check it (the API's
  `live_sessions.py` asserts it for its own runs). Work that follows a run (a session's title)
  starts only once it ends.
- Configured/loaded credential values remain private to trusted transports. `text_security.redact`
  scrubs model-bound history, arguments, instructions, task notes and tool results; intended
  provider authentication stays unchanged (coverage and limits:
  `docs/adr/2026-10-17-credentials-stay-in-trusted-transports.md`).

## What a request holds

- The system prompt is built once per session, saved on the session row and resent byte-identical
  on every unchanged run, permitting provider prefix reuse; the toolset's tool definitions are
  pinned beside it the same way. What differs between two sessions of one kind (the day it
  started, its cloud computer folder, the Connector custom instructions, the memory blocks, the
  Rolodex's index, the trigger's own instructions or a Subagent's assignment) goes in its session
  context, sent as a `developer` message ahead of the history, so every session of a kind sends
  the same instructions and tools, whatever the day, memory or job:
  `tests/harness/test_session_context.py` fails when the day, memory or job reaches the
  instructions of a chat, a job reading the main instructions, a routine's run, a brief, an Open
  item's check, an executor Subagent, a Compose press, the Coordinator's job or Round, the Rolodex
  reading, the tidy-up, the financial run, a Wake-up or first discovery. The prompt is built again
  by compression, at the next run of a session stored with another version, and when
  `config/models.yaml` names another model than the one the session's prompt was built for. New
  information mid-run arrives as a user message, a tool result or the Task note.
- The Task note is written into the conversation once, when the model must hear it, and never
  rebuilt after the history, so each request is the previous one plus what happened since:
  `tests/harness/test_each_request_grows.py` fails a chat whose later request changes or drops an
  item an earlier one sent. A private checkpoint's request goes after the history unstored, and
  compression prunes or summarizes the history (`docs/guides/harness/compression.md`). The
  transport sends reasoning items only back to the model that wrote them, so after a model change
  the earlier ones are not sent (`docs/guides/harness/frozen-prompt.md`).
- Per-turn context goes into the request copy: the current time and CRM context are added to the
  copy of the user's message sent to the model, saved beside the message (`api_content`) so later
  runs resend the same bytes, and never mixed into what the user wrote. Every reader takes
  `api_content` when set, else `content`.

## Model calls

- Every `ModelRequest` names its `cache_scope`, sent as `prompt_cache_key`
  `<profile>:<cache_scope>`: a run's calls use the session id, a side call its kind. It is a
  required keyword, so type checking fails a request without one. Callers size `answer_tokens` for
  the answer only: the transport adds the reasoning headroom to every call.
- Whoever makes the call records it with `atlas.store.usage.record_usage(..., task=...)`. `task`
  is a `usage.Task`, and type checking fails one not listed there; no check fails a call that
  records nothing.
- A side call nobody watches stream uses `OpenAITransport.reply(request)`.
- A failed call's `ModelError` message is what the user reads when a run fails, so it says what
  happened in plain words by status and never names the model's company or quotes it
  (`ModelNotSetUp.cause` names the server's missing or refused key for Esoteria alone); OpenAI's
  own words stay in the call's Trace. Nothing branches on the message: callers read `status` and
  `retryable`, and `retry_after`. No check holds the wording.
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
2. Record the change in its prompt's sources file, beside the prompts in `atlas/harness/`:
   `chat_prompt_sources.md` every change from v2's artifact, for the chat's prompt and Compose's;
   `coordinator_prompt_sources.md` every source and swap of the Coordinator's prompts, its job's
   and its hourly Round's; `background_prompt_sources.md` where each line of memory upkeep's, the
   Rolodex reading's and the tidy-up's prompts comes from (the settle's and the Open items
   cleanup's included); `subagent_prompt_sources.md` every change to each Subagent type's helper
   prompt, and the run sections of a routine's run, a brief, an Open item's check
   and the financial run. No check.
3. Every sentence of 30 characters or more that the prompt modules (`prompt_fingerprint.SOURCES`)
   write as one string is written once: a sentence two modules say is one constant in
   `prompt_sentences.py`, a sentence one module says twice a constant of that module
   (`tests/harness/test_prompt_sentences_once.py`; a sentence split by `+` passes it). A copy that
   only looks alike is a different sentence, and stays.
4. Everything the model reads says "the user": `tests/harness/test_the_user_in_model_words.py`
   fails "rep" in every toolset's tool definitions, the surfaces' prompts it lists and the bundled
   skills. It lists the chat, Compose, the main instructions (as a routine's run, a brief and a
   discussion read them), a Wake-up, an executor Subagent, the pages' chats, the Rolodex reading, the Coordinator's job and Round, the financial
   run, the tidy-up, the settle, the Open items cleanup and first discovery; it doesn't check a
   routine's run, a brief or an Open item's check as the background runs they are, or any other
   Subagent type's prompt. A new surface is added to its list by hand.
5. In the main instructions, a section or sentence that names a tool comes only with it;
   `tests/harness/test_prompt.py::test_sections_that_name_a_tool_appear_only_with_it` checks
   Where things go, People, companies and documents, the Rolodex, the LLM wiki, Skills and
   SearchPastChats, and the two tests after it the tool sentences inside Where things go
   (`tests/harness/test_prompt.py:725-742`).
6. Bump nothing. The prompt version is a fingerprint (`prompt_fingerprint.fingerprint`) of every
   module in `prompt_fingerprint.SOURCES` and every registered tool's declared description and
   parameters, never bumped by hand, and a session stored with another has its prompt built again
   at its next run. A module a source imports from is a source or is listed in
   `tests/harness/test_prompt_fingerprint.py` as one that only hands the builders state, or that
   test fails.
7. Words that differ between sessions go in the session context, never in the instructions.
   Mid-run, cards the user decided and Subagents that finished or wait go once as engine-owned
   `atlas_news` in the newest tool result's wrapper, as does a background command's news; a
   coding job's end goes the same way. A command's or coding job's news goes in the evidence of
   the next Task note instead when the run ended first and was woken for it. Where a new source's
   news goes is decided in code: read `docs/guides/harness/compression.md` first.
   `tests/harness/test_session_context.py` fails the day, memory or job in the instructions of
   the kinds it lists (above), and `tests/harness/test_each_request_grows.py` a chat whose
   instructions change between its requests.
8. Measure the prompt with `uv run atlas prompt [--surface <kind>] [--summary]`, which prints the
   system prompt and tools a kind of run sends and each section's size; measure a prompt with it
   instead of writing a renderer. No check.

## Map

Each topic's detail, moved from this guide unchanged. `rg -l '<name>' docs/guides/harness`, by a
module's name or a GLOSSARY word, finds its topic.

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

A topic's detail goes in its file, never here; a new topic is a new file in `docs/guides/harness/`
with a line in the map. `scripts/check_docs.py` fails a topic file no guide names and a pointer
outside `.scratch/` to one that doesn't exist. This guide and each topic file are capped at 10,000
words (`scripts/check_changes.py`); a topic file past it splits by topic. Why a guide holds only
rules and a map: `docs/adr/2026-11-14-a-guide-holds-rules-and-a-map.md`. Where a guide's words go:
`CODING_STANDARDS.md`, Definition of done, item 4.
