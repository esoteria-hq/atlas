# Memory and memory upkeep

Memory's blocks and the Rolodex's index, memory changes in the Task note, a Subagent's assignment, memory upkeep, and the retired evidence-backed saving. Moved from `atlas/harness/AGENTS.md`.

- **Memory** (`docs/adr/2026-10-09-memory-is-hermes-memory.md`,
  `docs/adr/2026-10-30-memory-follows-muses-files.md`) is `atlas.memory`, a leaf that reads only
  paths. The prompt builder puts `prompt_blocks()` (USER.md, then MEMORY.md, each headed as
  background about the user, not instructions) in the session context, frozen when the session starts, and after them
  the Rolodex's index (`rolodex_index.index_block`, for a run with `SearchRolodex`, never the
  reading's, which changes index.md as it goes, nor the financial run's, whose prompt branches
  before it): index.md's lines naming a page, within `BUDGET`
  (6,000 characters, beside memory's 4,000 a file), the pages last in touch first (a person by
  their top block's `last_touch`, read from the page index and never from the pages, a company
  or group by its people's, then the untouched by `updated`, index.md's order among equals; a
  line that doesn't fit in what is left is passed over for the next), under People, Companies
  and Groups; then everyone else by name under their company's name, people with no company and
  groups last, within `MAP_BUDGET` (6,000 more), past which each company shows its count of
  people, so the chat knows every page there is. A page added while the chat runs (a reading, or
  another chat) is told to it once, by its index line, in the next Task note
  (`rolodex_index.pages_added`, at most 30 a note); a line the threat
  scan flags, or holding the session context's tag, is shown as not shown, with why. It stays as frozen for the session, as memory's blocks do; the tools read
  the index as it is now. Each request's Task note carries the stores
  changed since then (`memory.context.current_memory_context`), but a Subagent's and the
  tidy-up's, whose prompts hold no memory (`task_note._reads_memory`), so memory that is simply
  there never reaches them as news: a store that isn't as the session was last told it (its newest
  note naming the store, else its frozen prompt; told once, and again when put back), as it is now with the time it was read, the user's profile first, an
  emptied one marked EMPTY, an over-long hand-edited one cut with a line saying so, and for each
  "don't relearn" marker the memory it was shown holds a line on (`rolodex_forgotten.topics_in` over `context.shown_memory`: its frozen prompt's memory blocks and its notes' copies, never its instructions; only a turn going when the user forgot the line still holds one, since Forget takes it out of stored notes and builds the session's frozen prompt again, `conversation_notes.forget_shown`), once,
  a line saying the user had Atlas forget what it knew about that topic: don't use it, bring it up
  or save it again. Each run gets
  a fresh `MemoryStore` in its `ToolContext`, which counts that run's failed consolidations, and
  the profile's database connection. How to hand work off lives in
  `Task`'s description and the Subagent's assignment in `assignment.instructions`
  (`.scratch/grokbot-subagents/spec.md`, drawn from Grok Bot's `Task` tool): the prompt its
  parent wrote; where the task came from, labelled by origin
  (`The user asked: “…”` from the root's task authority, `A routine the user accepted: …` for a
  routine's run, `Atlas's own look at a change: …` with the observation's source and time for an
  event), context and never a new request; its rules (it drafts what would send, share, spend or
  buy, and Atlas sends); and, only while the task family has a paid Sales quote still covering
  lookups (`store.sales_quotes.accepted`, the quotes `covering` checks), that quote's covered
  steps and what is left of each. Without one, a Subagent is given none of Atlas's 24 lookups
  (`research_and_lookups.ATLAS_LOOKUPS`: the four finders and the data partner tools), and asking for them is refused. A Subagent's send, launch and
  spend cards never run Stacked (`tools.stacked_sales`): their drafts come back in its report.

- **Memory upkeep** (`memory_upkeep.py`; Glossary: Memory upkeep): `MemoryUpkeep.tick`, one of
  the pass loop's steps (`api.own_work`, with `create_app(own_work={"memory_upkeep"})`), claims
  the hour's check (`store.memory_upkeep.claim`, at most once an hour per profile, any process)
  and starts one pass as an asyncio task beside the upkeep; `aclose` cancels a pass still going,
  whose messages the next pass reads again. A pass reads the messages past each session's stored
  progress in sessions the user's own words started (`store.memory_upkeep.new_messages`, root
  tasks with trigger chat or compose or a `run_kind.DISCUSSIONS` toolset; Atlas's words carried into a chat
  left out) and the lines the Rolodex reading handed over from the user's own mail and Slack
  (`memory.handover.waiting`, sent as `from_the_users_own_messages`), never the inbox or Slack
  itself, and the Glances past its own mark (`glances.since`, `GLANCES_AT_ONCE` characters a
  call, sent as `glances`; while more wait the pass calls again until caught up), and with none
  of these new records only how far
  it read. Otherwise one side call
  (`OpenAITransport.reply`, strict JSON `FORMAT`, `INSTRUCTIONS` in Muse's upkeep words: memory is
  not a transcript, transaction log, or work ledger; newer claims supersede older ones; a changed
  fact keeps its previous value in the line) is sent the new messages (the user's, and Atlas's
  replies cut to 1,000 characters as context) with USER.md and MEMORY.md rendered with their
  evidence in words and the Archived memory lines sharing the most words with what the user said
  (`archive.closest`, at most 10; the instructions say to update one rather than add it again),
  and the "don't relearn" markers' labels (the instructions say to give no learning on them), at
  the `memory_upkeep` effort, recorded as `memory_upkeep` with no session.
  A learning is kept only when its `words` are in the user message it names (case, spacing and
  curly quotes aside; a string `message_id` names a handed-over line, and the learning is learned
  from its email, `memory_handovers.said_in`; a Glance's id names that Glance, the learning learned
  `glance` with its app, title and address, and only about the user: never `heard` nor
  `about_someone_else`), that message still exists and it names nothing
  the user said to forget (checked again by `apply`, `forgotten=`, under the writer's lock for a
  line it writes); `memory_handovers.leave_notes` leaves a Rolodex note from the upkeep for each
  about someone else it names (`about`, `about_kind`), `memory.upkeep.apply` applies them
  (`docs/guides/engine/memory.md`), the handed-over lines are marked taken and only then is progress
  recorded (`mark_read` and `mark_glances_read`, never moving back).
  Direct chat saves use the source message's stored time, so a delayed model answer never makes
  old words newer than a correction or an email sent while it was answering.

## Evidence-backed saving (2026-10-19, retired)

Retired 2026-10-23 with the move to Rolodex pages (`docs/adr/2026-10-23-the-rolodex-is-an-llm-wiki-of-markdown-pages.md`). The nightly reading files what Atlas learns about people, companies, deals and commitments into pages; during the day a run writes a page, with the page tools, only for what changes what Atlas may do or what the user asks to change. A rebuilt session's prompt no longer pins `knowledge_save` or `knowledge_save_status`.
