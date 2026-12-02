# Routines

Reading a Compose press and a draft's revision, reading a routine, routine memory and monitoring, reusing completed chat work, brief workflows and routines Atlas schedules itself. Moved from `atlas/harness/AGENTS.md`.

## Routine setup

Agent.read_app_act reads a Compose press over Atlas's own window as one of the say phrases
showing (several when they fit about equally) or a verb on its lit card (`app_act_reading.py`:
a lit card's plain words without a model, else one strict-JSON side call whose input is the
words, phrases, the lit card's yes word and flags as data; a failed call, an unknown id, or a
card verb with no card lit is `none`; a phrase that sends comes back alone only on a plain send
word, `sends_plainly`; the model's approve stands only on a plain send word or the yes word
with no not-yet, condition, joined change or question, `commits_plainly`; a value is `amount`
and `currency`, the code kept only when the words name it, `currency_named`, so "dollars"
alone is no currency). Agent.revise_draft makes the change a waiting card's editable fields
are asked in words (`draft_revising.py`: one strict-JSON side call answering `revised` with
the fields given, or `unclear` with a question or `cannot` with why, today's date in the user's
zone; an answer of any other shape is None); the API checks a revision as an edit and refuses
the others in their own words.

Agent.read_routine passes the Profile database into bounded interpretation, including connected
identities and the tools a saved routine's run can use (`routine_reading.tool_catalog`:
`definitions("routine")`, a name and a first sentence each) to judge what the work needs. Its
strict reading is the routine's four fields in flat form (name, task, schedule or `at` or an
`event`, the public pages a schedule watches, `ends_at`), which `api/routine_triggers.py` turns
into a trigger; a missing choice is returned as `problem` without doing the work. The optional
routine_control callback follows existing opaque tool ports; only app.py binds it. A routine's
four fields reach its runs as the routine block in their instructions, and an Atlas-made one's
limits as the Task note's `inherited_scope`, never as task authority, and never narrow its run's
tools. Edits cannot change an admitted execution.

## Routine memory and monitoring

See `docs/specs/2026-10-11-routine-memory-and-monitoring.md`. All routines receive scoped memory
through scheduler admission; `UpdateRoutineProgress` is available only to the owning root proactive
execution. Transactional successful completion commits staged progress; failure/Stop retains
unfinished evidence. Explicit monitoring settings travel through the shared proposal contract.
Fresh public-page comparisons run asynchronously before model dispatch, with separate observed
and handled snapshots. Quiet completed checks remain in routine history and omit default
Approvals cards/notifications; failures, questions and deliverables remain visible.

## Reusing completed chat work

See `docs/specs/2026-10-11-chat-task-to-routine.md` (its recipes are gone: a routine is four
fields, `.scratch/routines-rework/issues/04-routine-is-four-fields.md`). Root chat has a bounded
`ReadRoutineSource` read of completed root tasks in that chat; ambiguous reads return candidates for
clarification. Recorded source choices, results and retained-file previews are historical
evidence, never inputs: what to gather fresh each run and how to present it go into the routine's
instruction (`UpdateRoutine`). Instruction edits reset memory, timing/title edits preserve it.
The Routines page's sentence reader (`routine_reading`) drafts by the writing-routines skill, whose
text its caller (`api/routines.read`) pastes after the reader's instructions; the harness loads no
skill itself.

## Brief workflows

See `docs/specs/2026-10-12-brief-skills-and-delivery.md`: effective personal skills replace bundled
brief packages completely, with enforced source queries. Built-in routine occurrences produce
morning, pre-meeting and transcript-ready write-ups through independent durable Tasks. Completed
Markdown is retained for document readers, meeting context and notification destinations.

## Automatic routines (2026-10-13)

See `docs/adr/2026-10-13-atlas-schedules-routines-from-any-work.md` and
`.scratch/atlas-self-scheduling/spec.md`. Goal-bounded future work is saved through the shared
engine tool port by `UpdateRoutine` with a `goal`, from chat, Compose, a card's discussion,
routines, events, proactive work and narrowed subagents alike
(`docs/adr/2026-10-29-routines-save-without-a-yes.md`). The gate before acting and ownership
fences still apply; model arguments cannot select an authority source. A run moves its own
routine's next check with `UpdateRoutine` update and ends it with delete; a run an outside message
started has those changes held for the user's Allow once. Inherited deadlines constrain changes.

Origins and scope survive chat deletion. Same-dispatch recovery is separate from conservative
subject/instruction/trigger/end-date matching; reuse retains all origin links and intersects their
limits. Stop cancels same-goal derived work transitively; successful completion preserves it.
Pause fences derived work, resume skips expired slots, and stopped goals require new user direction.
Material user edits detach obsolete derivation links and reset scope; timing/title edits keep memory. A routine Atlas schedules for an Open item
(a goal routine's `open_item_id`, else the item whose check the run is, else the one item the
run added or changed) is tied to it (`open_item_routines`). Resolving the item stops Atlas's tied
routines through the Stop path, records the resolution on each tie and names them in the result;
a routine the user made or turned into their own goal by a material edit is never stopped that
way, nor one still serving another open item. A tied routine's own run that resolves the item ends
the routine and finishes (`.scratch/proactive-rounds/issues/05-closing-an-item-stops-its-routines.md`).

Occurrence identities persist privately at admission. A run says itself whether it is quiet
(the structured UpdateRoutineProgress outcome; an Open item's check starts quiet), from what its
instruction asks for. Reminders, requested deliverables, questions, published results/actions and
meaningful failures surface the same occurrence on Approvals. Temporary reads retry durably with bounded backoff; unchanged work and recoverable
retries send no notice. Research can precede a separately persisted card-delivery time. The
Routines details expose reason, origins, end constraints and Stop. Live-model and server acceptance
are tracked separately from scripted behavior evidence in the feature verification document.
