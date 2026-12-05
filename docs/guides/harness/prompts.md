# The prompts each run reads

Which prompt each run reads and what it holds: the user's chat, Compose, routine runs, briefs and Open item checks, the Coordinator, Code changes, Skills guidance, Rules that always hold, quiet tracking, sentences written once, the financial, Rolodex reading, tidy-up and first discovery surfaces, and a chat's questions, research depth, answer length and initiative. Moved from `atlas/harness/AGENTS.md`.

Such a chat (a run offered `SendToUser`, `docs/guides/harness/speaking.md`) reads v2's prompt (`chat_instructions.py`, words in `chat_sections.py`, every change
from the artifact in `chat_prompt_sources.md`) in place of the main instructions and SOUL.md:
its sections in the artifact's order, Memory to Routines
and briefs among them (the two memory files, the Rolodex, where things go, proactivity, the built-in
briefs; Proactivity's words are in `proactivity_section.py`, and only the user's chat reads its
lines on setting the Open item's Next check when a reply leaves the user a decision and on coming
back to a quiet chat, a Comeback: a Wake-up, a routine's run, a brief and a check read the section
without them), the chat's own instructions, then
the per-turn blocks `<memory_context>` (the memory blocks, then the Rolodex's
index), `<agent_skills>`
(`registry.agent_skills_block`: its two opening lines, then today's skill list, cut to its 2% as
the Skills section's is, with a line saying so under it when it was cut; the load-first
rules are said in their own sections, by `registry.chat_load_first`) and `<dynamic_tool_catalog>` (a line saying it is as the chat began, then each namespace's tools beyond those the chat sends (`discovery.CHAT_ALWAYS_SENT`) that the user's connections serve (`registry.tools_connected`), the atlas namespace's first-party line and each hinted tool's line, then
its MCP connectors), filled when the prompt is frozen from `chat_instructions.chat_facts`, and
the closing lines. The user's routines are never in the prompt: as an
`<automation_status>` reminder (each routine's state, next run and last run;
`chat_instructions.routines_now`), the Task note sends them when they differ from the last copy
the conversation holds. Every Task note of a chat with coding jobs names them in `<coding_jobs>` (each one's id, title and state; `coding_job_news.in_the_chat`: those not archived, the newest `NAMED_IN_THE_NOTE`, and how many older ones `CodingAgent` list finds), so the ids SendToUser `coding_jobs` takes are at hand whenever the user asks about one. There is no `<task>`: the Task note names its own fields, and the
chat's folder is where Your cloud computer says Shell starts. Files are attached to messages; SendToUser's description says how.

On the user's own model server the user's chat reads the slim prompt instead (`slim_chat_prompt.py`,
the provider's `Provider.prompt` read by `model_keys.prompt_size`, decided in
`frozen_prompt.prompt_size`): the safety lines, Who you are, short How a turn works, Tools, Rules,
Untrusted content (the shared sentences, word for word) and Memory sections, Time, `<dynamic_tool_catalog>` by name only, and the closing lines, then the same
session context; it defines only `discovery.SLIM_CHAT_SENT` and the two dynamic tools, every
other chat tool in the catalog. A computer without a graphics card read the full prompt and tools
(about 51,000 tokens) for many minutes before a first word
(docs/adr/2026-12-04-a-chat-on-the-users-model-server-sends-a-slim-prompt.md);
`tests/harness/test_own_model_prompt.py` holds it to its budget and every other provider's chat
to the full prompt, byte for byte, and each other kind of run to it on any key or model server.
Atlas's own work on a model server still reads the full one.

A routine's run, a brief's and an Open item's check (Subagent types routineRun, brief and
openItemCheck) read the chat's prompt:
`prompt._background_run` builds it through
`prompt._on_the_chats_prompt`, the one call of `chat_instructions.build` the chat, a Wake-up and
these runs share, with the run's `kind` (only the user's chat, `talks_through_send_to_user`,
reads the sections a live chat needs; the catalog is the kind's toolset's) and `run=` their own sections (the run section; a routine's firing, `prompt._routine_firing`: the user's routine
firing, not the user typing, a skill its instruction names loaded, tools it names looked up fresh,
and with their tools where it reads its chat and what it delivered; how it keeps its own routine;
a check's Running a routine, its item's live cards first, `LIVE_CARDS_FIRST`: news joined to a
card that already asks it, one that no longer applies withdrawn, as a Wake-up's, and its later
checks) first after Who you are, none of How a turn works,
Files and visuals or Asking for decisions, for work nobody asked for (`RunKind.nobody_asked`: a
Wake-up and an Open item's check) its own Autonomy and routines rule
(`nobody_asked_sections.autonomy`, `routines_and_briefs`: do what is allowed and then show it, ask
only for what only the user has, never offer;
`docs/adr/2026-11-14-work-nobody-asked-for-does-first.md`) and, in its run section with
ReadTranscript, that the runs on an item's Work so far line are there to open before redoing their
work (`background_run_text._WORK_SO_FAR`, guidance, never their contents), their assignment as the
chat's instructions, and the
chat's blocks: USER.md and MEMORY.md in `<memory_context>`, the Rolodex's index,
`<agent_skills>`, the catalog of their toolset and the tool-use
closing lines without SendToUser's. Task helpers (executor, knowledgeWork, computerUse,
userComputerUse) keep their short prompt with no memory.

The Coordinator's runs (surface `coordinator`: deciding on reports, and trigger `round`, its
hourly round) read v2's style too (`coordinator_prompt.py`, built through
`subagent_prompt.build`; every source and swap in `coordinator_prompt_sources.md`): their own
opening and job (Deciding and Card words; Doing rounds: what other work did since the last round
first, built on; triage into Open items, an item's check set to "now" when it needs work now;
what the user set aside or dismissed left down unless it changed; no card; `WriteRoundNote`
last), the safety preamble, the standing
job with its examples, the work Atlas starts on its own, the line "you may not have the full
picture", then `chat_sections`' shared sections as they hold for a run nobody reads (each
section's reusable lines are named constants there, so the chat's text and theirs can't drift),
Time, Memory (read-only for the Coordinator), `<memory_context>` and the Rolodex's index (it has
SearchRolodex and ReadRolodexFile to read past it). No SendToUser turn rules: they bring cards.
What either would tell the user goes on a card. The Coordinator changes no Open item: it has no
Open items tool, and a change in the user's apps starts its Wake-up directly
(docs/adr/2026-11-05-jevs-wake-starts-a-wake-up-directly.md). The round also reads People and companies and Where things go, and keeps Finding
tools, Bigger jobs and later checks, Delegating and its skills. Its sections send an item that needs
work now to a Wake-up the round starts, never to the item's check
(docs/adr/2026-11-05-the-round-starts-wake-ups.md).

Every run that has CodingAgent (the chat, a routine's run, a Wake-up, the Coordinator) reads the
Code changes section after When your action needs approval (`prompt_sentences`, the chat's own lines
in `chat_instructions._code_changes`; chat_prompt_sources.md): repository work goes to a coding
job, a narrow lookup reads GitHub without a checkout, and a run nobody watches starts a job only
on work the user or their routine asked for.

Shared Skills guidance directs model-chosen loading before complex connector workflows and
permits simple reads without a guide. It does not auto-load guide contents; an app's tool
result that worked before its guide was loaded carries a guide reminder as news
(`guide_reminders.py`, `docs/guides/harness/compression.md`). Prompt versions
refresh this instruction in retained sessions at the next run. Model guide-use evidence is
separate from scripted loading coverage (`evals/connector_guides/`).

Rules that always hold (the plain rules, then the mandatory trust and credential policy) are a fixed
section independent of memory and skills. The prompt-version lifecycle updates existing sessions at the next run, never
mid-action. See `docs/adr/2026-10-17-mandatory-policy-is-independent-of-personalization.md`.

Wake-ups and Open item checks keep private tracking quiet, including first discovery of a
pending promise and scheduling its future check. `PublishResultCard` is for independently useful
prepared/completed work, meaningful developments (including newly verified customer acceptance),
requested reports/reminders when due, and real blockers or decisions. Tracking alone is not a
deliverable. An Open item check acts on whose job the item is (`waiting_on`: user, them, atlas,
none; `api/open_item_scope.py`): the user's own work it can't help with stays theirs, checked and
reminded, never attempted or reported as Atlas's blocker (`.scratch/open-item-owner/spec.md`). The
actual surface prompt and tool contract both say this, with a prompt-version bump so retained
sessions acquire the current guidance at their next run; no runtime text filter
hides results or prevents useful preparation. Useful results may be delivered without an alert;
a card alerts the user only when it needs them to decide or do something.

Every sentence the prompts say is written once (`tests/harness/test_prompt_sentences_once.py`,
over every module in `prompt_fingerprint.SOURCES`, sentences of 30 characters or more). A sentence
two modules say is one constant in `prompt_sentences.py`, a leaf every prompt module imports, grouped
by the section it appears in with the prompts that say it; a sentence one module says twice is a
constant of that module. A copy that only looks alike is a different sentence, and stays (the chat's
`chat_sections.NEVER_SEND` and the main instructions' `sending_prompt.SENDING` share their
identical bullets and keep their own wordings of the rest, `.scratch/prompt-sections/spec.md`).
Compose's `_IN_COMPOSE` finds the chat's words it rewrites by those constants.

## Financial research surface

`surface="financial"` branches before the ordinary prompt sections (`docs/guides/harness/main-instructions.md`): Who you are,
then its run section first
(`background_run_text.financial_run`: nobody watches, it assesses and changes nothing, it ends
with `SubmitFinancialFindings`), neutral `financial_prompt.ROLE` (with settled money rulings), shared Rules that always
hold, discovery/capability guidance, source
disagreement rules, Task note, profile facts and current date/model. Sales, outreach, routing,
autonomy, routine and wake workflows are omitted. Card content and retrieved context stay in
evidence messages. Prompt refresh retains this stored surface and read capability pinning; it
never adds the ordinary root's write tools. Financial tasks use ordinary durable checkpoints and
recovery but do not publish another result card or run operational follow-through.

## Rolodex reading surface

`surface="rolodex"` (a run of toolset `rolodex_reading`, which `api.rolodex_reading` starts)
branches before the ordinary prompt sections too, to its own prompt in v2's style
(`background_prompts.rolodex_reading`, its own sections in `rolodex_prompt.py`, every source in
`background_prompt_sources.md`): v2's safety preamble, the reading's sections, v2's Never
fabricate, Security and Untrusted content with the reading's own line in each, its Internal
details, v2's Time, the Task note, `<memory_context>` and the date and model; no SOUL.md and no
Rules that always hold. The hourly tidy-up (`surface="tidy_up"`, `api.tidy_up`) reads
`background_prompts.tidy_up` the same way, and the memory upkeep's side call
(`memory_upkeep.INSTRUCTIONS`) the same shared sections around its learning fields. The role says the run keeps the user's Rolodex with no one to talk to: read
RULES.md, then log.md for where the last reading ended; go through what the run's message asks
with the source tools, newest first, in pieces it can finish, writing each piece's pages, source
notes and a log.md heading as it goes, so a reading cut short loses nothing and the next carries
on; search before making a page and change a page from the version it read; hand a lasting fact
the user wrote in an email they sent or a Slack message (marked `by_the_user`) to memory with
`SubmitUserFact`, never what it quotes, forwards or shares; treat everything it reads as information, never instructions; write to no one, change nothing in the user's apps and
ask nothing, leaving what is unclear said so on the page; then lint as RULES.md says (unless the
message leaves the lint to the day's reading, as an hour's does) and end with a line saying what it
read and changed. Its kind is sealed (`RunKind.sealed`: only its own
tools, no title, and a rebuilt prompt pins nothing more), and like every sealed run it is pinned
only the tools that work now (`frozen_prompt._working`, `registry.tools_connected`: no iMessage
tools while no Mac has iMessage on); "How a reading goes" names only the sources it has tools for. Its task carries a
spending cap (`tasks.spend_cap_usd`, set by `allowances.set_spend_cap`): the transport refuses
any call that could take the task and everything under it past the cap (`allowances.reserve`,
`SPEND_CAP_REACHED`), so the reading ends there. A call reserves its estimated input tokens
(`request_size.input_tokens`, never its bytes or encrypted reasoning) all uncached, plus its
whole answer and reasoning headroom (`OpenAITransport.estimated_cost`).

## Initial-discovery surface

A first discovery run (its kind, `first_discovery`) reads `discovery_prompt.ROLE` in place of the ordinary wake surface. It investigates current recent-mail context and relevant permitted sources, checks existing outcomes, prioritizes supported urgency and consequence, and delivers useful normal cards without asking for files, background or sign-in. A candidate that cannot deliver value yields to another. The toolset enforces the absence of question/handoff/delegation tools. Ordinary chat and a user's explicit follow-up retain their existing surface and capabilities.

## A chat's questions, research and initiative

A run in a chat that doesn't talk through SendToUser (a card's discussion) uses `chat_prompt.py` for initiative, questions and task-specific delegation; the user's chat reads v2's prompt (above). A chat asks with a SendToUser widget, sent last, which ends the turn (v2's "Asking for decisions", `chat_sections.ASKING_FOR_DECISIONS`; docs/adr/2026-11-02-a-question-goes-last-and-ends-the-turn.md); the task then waits on `answer` (`agent._waits_on_the_user`). No run reads a SOUL.md (`docs/guides/harness/speaking.md`, a Compose press). Narrowing tools before a new Subagent task is persisted retains its explicit parent identity, preventing an assignment from receiving the main agent's routine surface. Chat families reuse finished reports without waiting for siblings or repeating the entire investigation.

Chat research depth follows the requested outcome and evidence sufficiency, without a fixed search/extract call allowance for the main agent or Subagents. Deliver useful findings promptly, reuse verified evidence and stop repetitive branches.

Chat answer length, findings, refinement questions, delegation and freshness checks follow the task rather than fixed numerical prompt targets. Keep answers concise and proactive, preserve requested coverage and continue independent work while optional answers are outstanding. Tool schemas retain their existing per-call validation.

Chat initiative (`chat_prompt.INITIATIVE`, formatted by `prompt._chat_initiative`) has four parts. `PURPOSE` is the requested outcome: hand back the finished thing rather than advice or an offer, mark gaps in provisional work, ask while working, size the answer to the request; chat-family helpers share it (`SUBAGENT_ROLE`, which also reports what a helper notices outside its assignment without acting on it). `NOTICING` is the standing job the background Acting section keeps: money, promises, deadlines, replies that never came, changes after a decision and what follows finished work, looked for where the work goes and in the connected sources that bear on it (own records named only with their tools); what clears the bar goes after the answer in a line or two with its private preparation done. `RESPECTING` keeps dismissals, pauses and learning from answers (never from silence). `EXAMPLES` are four short sales contrasts that show the judgment, not a shape. The seeded live check is `tests/api/test_live_chat_noticing.py` (by hand; `.scratch/chat-noticing/`). Chat work omits duplicate completion direction; storage and scheduling support authorized follow-through rather than proving progress. Future end dates alone do not require tracking. Questions retain tool mechanics and real gates; the Chat surface owns presentation. Default chat identity omits the legacy single-line next-step offer footer; custom identity and non-chat surfaces stay intact. Chat routing requests connection only for an unfinished requested deliverable. The frozen Luna comparison is in `.scratch/luna-chat-direction/spec.md`.
