# Compression and the Task note

The Task note written once, news on tool results, what the note carries and its sizes, the trusted and evidence split, compression's trigger, summaries, pruning, saved results and a Subagent's report. Moved from `atlas/harness/AGENTS.md`.

Task notes use a typed trusted/evidence split: authenticated authority and application guidance
stay in the final developer message; reference state, reports, current Memory and skill changes
arrive in a labelled evidence message immediately before it. Request-size estimates include both
messages and serialized result metadata. See
`docs/adr/2026-10-17-task-evidence-is-separated-from-developer-authority.md`.

- **Compression and task continuity** (`compression.py`, `task_context.py`, `request_size.py`;
  `docs/specs/2026-10-11-atlas-compaction-continuity.md`). The Task note is written into the
  conversation once, when the model must hear it, and never rebuilt after the history
  (`docs/adr/2026-10-22-the-conversation-is-written-once.md`, amending the 2026-10-15 and
  2026-10-17 decisions; `conversation_notes.py`): `write` stores it after the newest message
  (`sessions.add_note`, `StoredNote`, the `message_notes` table) at a run's first call, after the
  user's words the run takes in and with a request Atlas makes; `after_summary` after a
  compaction, as the newest; a private checkpoint's request goes after the history unstored
  (`private_request`). Mid-run, cards the user decided (the `approvals.take_outcomes` line) and
  Subagents that finished or wait (`tasks.parent_told`) go once as engine-owned `atlas_news` in
  the newest tool result's wrapper (`source_evidence.tool_result`), as does a background
  command's news (`command_news.py`: how it ended, the line its watch matched), which goes in the
  evidence of the next Task note instead when the run ended first and was woken for it, with the
  trusted `command_news.WOKEN` request; a coding job's end goes the same way (`coding_job_news.py`:
  its state, branch, commits and summary, with `coding_job_news.WOKEN`, Grok Bot's revival: tell
  the user only what is new and relevant or what they waited on, and stay silent on news that is
  stale, irrelevant, already handled or a duplicate). Grok Bot's guide reminder goes there too,
  in every run offered `Skill`, chat or not (`guide_reminders.py`): after a step whose app call
  worked, one line per app whose Connector guide no Skill call in the active history loaded
  (its SKILL.md; a reference file alone doesn't count), the guide being the one the tool lookup
  names for that call (`registry.call_guides`). Nothing is stored for it: each step reads it
  again from the history, so it comes on later steps until the guide is loaded and again after
  a compaction drops the load
  (`docs/adr/2026-11-16-an-apps-tool-result-reminds-atlas-to-load-its-guide.md`). The transport sends each
  stored note right after its message as written: reference evidence on the user channel, then
  a trusted `developer` message. Size estimates count them. The trusted part opens `[CURRENT TASK]` and carries its origin (chat, compose, routine, task_continuation,
  atlas_initiated or subagent), the live capability
  line for the run's tools (`registry.capability_line`, which `atlas.tools.capabilities`
  builds), authenticated authority and latest corrections. Separate evidence carries its
  time and connected accounts, `assignment`, child outcomes (each with `worked_for`, how long it really ran, measured from its runs by
  `task_context.worked_for`, as CheckSubagent and the parent's news line also give it; wait reasons and bounded,
  redacted sign-in handoff reasons), recorded tool status/receipts, checkpoint data, the names
  and sizes of its root session's Notepad pages (`notepad_pages`, never their words), memory
  changed since the session began and the skills changed since then
  (`task_note.skill_changes`: only those, never the whole catalog again, plus, by name, each
  skill a `Skill` result in the active history loaded (`skill_loads.py`, which a summary's
  "Skills you loaded" line reads too) at a package version the live catalog no longer lists, with
  "reload it"), and, when due, the
  Subagents' report note, the wrap-up request or the To-do reminder. `instructions` is the frozen
  prompt alone and nothing is rebuilt after the history, so each request is the previous one plus
  what happened since. A wrap-up call
  (checkpoint, Check-in, Subagent limit) keeps the run's tools with `tool_choice: "none"`, so its
  prefix matches too; a run narrowed by `allowed_tools` (a brief's, a Subagent's) builds its
  prompt and tools once per session.
  The 250K operating trigger uses the provider's measured input while it is valid, never raised to
  a character count, and the complete request estimate only without one; encrypted reasoning
  counts nothing in the estimate (`request_size.py`). Route capacity independently reserves
  answer/reasoning room. The summarizer is given the current task's ask and the user's directions
  (`compression_text.CURRENT_TASK`), so the summary's Active task is that task even when its
  newest messages sit in the tail; other requests go under Earlier requests. Code, not the
  summarizer, ends a summary with the skills loaded so far (`compression_text.LOADED_SKILLS`: the
  earlier summary's names, then each successful `Skill` among the compacted messages, once,
  in load order) and "Reload one with Skill before relying on it."; no skill text is resent,
  and a chat that loaded none has no such line.
  Coverage-aware GPT-6 Luna/high summaries keep original identities and task-scoped coverage;
  older resumable tasks retain originals outside their own summary coverage. Summary sources/output
  redact credentials and retain exact source anchors. Rewrites compare captured generation,
  owner/epoch and direction/Stop state, so stale summaries never overwrite current work.
  Classified summary/checkpoint retries persist eligibility; ineffective or invalid summaries
  leave originals intact. Failed soft compression proceeds only with a fitting full request.
  Compression first prunes, with no model call (`prune.py`, Hermes's prune pass): an old tool
  result the same as a later one becomes "Same output as the later call <id>", one over 200
  characters becomes "<tool> returned N characters (saved as saved/<name>.txt)", as its model
  text (`api_content`) only; when that brings the next request under 80% of the trigger
  (`PRUNE_TARGET`), nothing is summarized; after OpenAI refuses a request as too large it always
  summarizes. One model response's tool results share 200,000 characters
  (`tool_results.TURN_CHARS`): a result past it is sent as a short preview of its saved whole.
  Provider overflow/indivisible instructions become recoverable context waits.
  Attached/tool/child source data over 40,000 UTF-8 bytes (`task_sources.SOURCE_BYTES`, Grok
  Bot's size for a connector result it writes to a file) becomes a saved result of the reading
  task's session (`saved/<name>.txt`, read with `Read` and `SearchFiles`), its start (20,000
  bytes of whole lines) and end (4,000 bytes) sent after a line naming its path, size, lines and
  the offset that reads on from exactly where the start stops; tools that cut their
  own output (a `Read` page, a Rolodex file, WebFetch's pages, Slack's messages, a note) cut it
  within that; `Read` and `SearchFiles` results are pages already and never saved again, nor is a
  tool catalog (`GetDynamicTools`, `SearchAppActions`), which cut would hide tools; authored directions remain
  intact. A Subagent's report reaches its parent, in the
  Task note until the parent has been told it and in every Subagent tool's result, at most 12,000
  characters (`task_sources.report`); after that the note keeps one line. The note is a status
  card under 12,000 characters (`task_context`): a step whose result the request sends is named
  only, another keeps one line and its saved result; a field over 2,000 characters becomes one
  line and a saved result; the user's newest directions stay word for word within 4,000 characters
  after a line saying where the earlier ones are saved; reviewed action outcomes (what was sent or
  bought) stay whole, newest first, within 6,000 (`action_cards_earlier` says where the rest is).
  A decided card also says what the user did with it: a sent one's `what_went` (who it reached,
  its subject and its own words after the user's edits, whole up to 2,000 characters, else their
  start and where the whole is saved; `approval_outcomes.what_went`), in place of those words in
  its payload; the fields the user edited (`edited_by_user`); and, when an Atlas card owns the
  work, the Open item that card belongs to as it stands now (`open_item`: its text, status,
  done_when, next, waiting_on and check time). The engine changes no item on a decision; Atlas
  keeps them in step (`ON_YOUR_OWN`). Finite call and bulk reader
  bounds are inventoried in the behavior spec.
