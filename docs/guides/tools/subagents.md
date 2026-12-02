# Subagents and the to-do list

The Subagent tools (Task, CheckSubagent, MessageSubagent, StopSubagent), Subagent types and their tools, reports, and the Task-local to-do list. Moved from `atlas/tools/AGENTS.md`.

- `Task`, `CheckSubagent`, `MessageSubagent` and `StopSubagent` are Grok Bot's Subagent tools,
  with its names, arguments and descriptions (`.scratch/atlas-harness-v2/spec.md`, Tools). `Task`
  takes `description` (a short title, shown in the Task panel), a self-contained `prompt`,
  `subagent_type`, and optionally `resume`, `run_in_background` and `file_attachments`, with
  Atlas's own `readonly`, `video_url` and `at` beside them. Its description lists the types a
  run may start, but a chat's points to its `<available_subagent_types>`, which describes them
  once; its result names the Subagent by
  `subagent_id`, which the other three take (`all: true` stops every one). As Grok Bot's does, a
  Task result carries a `notice` when its prompt names a tool the parent has and the Subagent
  lacks (a name shaped like `SendEmail`, not a word like Read), each with why, telling the parent
  to do those steps itself (`delegation._lacks`). The type's manifest (`subagent_types.py`,
  `registry.subagent_manifest`) gives its tools of the parent's offered ones and names the reason
  for every tool it lacks; `tests/tools/test_subagent_manifests.py` fails on a tool in no group.
  The groups that are a fact the tools declare come from the declarations (the browser and the
  screen computerUse drives, and the recordings, `browser_state.on_the_screen`); the rest are the
  Subagent policy of their own, each with its reason sentence and its members.
  Shell and AwaitShell go to a Subagent only when a command has somewhere to run, a cloud computer
  or one of the user's registered computers with Commands switched on (`delegation._runs_commands`; issue 74 of
  `.scratch/verification-2026-11-03/issues/`).
  An executor gets the work tools but never the browser, sends, money, changing memory, routines,
  skills, the to-do list or more Subagents (executor and knowledgeWork read memory with
  RecallMemory, as Grok Bot's do; the to-do list is the main agent's, as Grok Bot's helpers lack
  it); only computerUse drives the browser, so a Subagent's sign-in comes only from
  one (`docs/adr/2026-10-30-subagents-come-in-grok-bots-types.md`). Each type's system prompt is
  Grok Bot's helper prompt for it, word for word with Atlas's names and product words; brief,
  openItemCheck and financial open with a run section in the layout of Grok Bot's routine run
  (`harness/subagent_prompt.py`; every swap and drop in `harness/subagent_prompt_sources.md`).
  The Subagent's instructions are its assignment built from the prompt, where the task came from by origin, and the task's
  paid quote (`harness/assignment.py`). A session stored with their old names (`subagent_spawn`,
  `subagent_start`, `subagent_check` and the rest) or old arguments (`task_id`, `text`,
  `attachments`) keeps working: it is offered the tools as named now on its next run, its stored
  calls are sent to the model as the tools take them now, and a call by an old name or argument
  runs (`atlas.tool_names.OLD_ARGUMENT_NAMES`, `docs/guides/tools/tool-declaration.md`). A Subagent is
  given Atlas's own lookups only while its task family has a paid Sales quote still covering
  lookups (`store.sales_quotes.accepted`; `sales_quote.py` in `docs/guides/tools/sales-quote.md`), and asking for them without
  one is refused; it never proposes one.
  A run that assigns Subagents ends its reply, and each finished Subagent batch wakes the parent
  once (`subagent_reports.wake_parents`). `Task` with `run_in_background: false` holds
  the call until the Subagent finishes, waits or gives its work back for a restart, or
  `execution.subagent_wait_seconds` passes (then its result arrives as a message); a result read
  so is not delivered again. A restart that cuts the call off is answered by reconciliation with
  the Subagent it started (`api/reconciliation.py`), so the next engine never starts it twice.
  `resume` continues a finished Subagent any task of the same conversation started, in its own
  session, as its next message, keeping its readonly setting (asking another is refused); a
  running one is refused. `CheckSubagent` adds each Subagent's five most
  recent steps; given a `subagent_id`, it and `MessageSubagent` answer with that Subagent, of any
  turn of the conversation. `MessageSubagent` to a Subagent not running here (queued, waiting)
  stores the words in its history, which its next run reads, except one waiting on the user's
  Hand back (a helper's own hand-over, kept from before the chat alone handed the user the
  screen, `docs/adr/2026-11-19-the-chat-hands-the-user-the-screen.md`): the hand-over ends only
  on the user's press, as Grok Bot's does, so that Subagent
  takes no message and no `StopSubagent` from the chat, each refused with what the user presses
  instead (`harness/delegation.py`, run 2026-11-17-07-41-04-32650); neither the user's Stop nor
  a StopSubagent from above ends one (`tasks.stop`, `docs/guides/harness/stop.md`). `MessageSubagent` to a running Subagent
  answers once its run reads the words, or after `READ_WITHIN_SECONDS` with them still queued
  for its next step; a Subagent whose run ends asking the user to Take over
  first drops them unread (`RunControl.hand_over`, Grok Bot's undelivered steer), and the chat is
  told nothing was sent. A readonly executor lacks every
  tool that changes something or leaves something behind (a draft, a published, written or
  deleted file).

## Task to-do lists

See `docs/specs/2026-10-11-atlas-task-todos.md`: optional durable Task-local TodoWrite progress,
revision/owner/direction fences, bounded current context and read-only shared Task panels.
Statuses are recorded claims; plans, goals and new completion/continuation rules are deferred.

Chat Subagent reports are delivered incrementally as each finishes; background batches retain whole-batch delivery. `ReadConnectedFile` can recover a mail attachment from fresh metadata using its exact filename and thread, optionally narrowed by message; ambiguous names are refused. Mac file search keeps PDF separate from document; a search for a document whose format isn't known omits kind.
