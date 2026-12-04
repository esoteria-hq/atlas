# Routines

A routine's state, schedules and timing, suggestions, rewrites and descriptions, saving with no yes, routine memory and monitoring, a routine's run, reusing completed chat work, and routines Atlas schedules itself. Moved from `atlas/AGENTS.md`. A code path in it that doesn't start at the repo root (`store/vault.py`, `api/rounds.py`) is under `atlas/`.

- A routine's state lives in three stores: `routines.enabled`/`next_at`, its goal's
  `routine_automation.state` and the fence of the user's Pause or Stop on its runs
  (`routine_controls`). Every stop, pause, resume, Switch on and new goal goes through
  `store/routine_states`, which writes all three together. A Pause or Stop holds every ready run of the routine but the run that stopped its own
  routine (an Open item it closed), recorded with the Stop (`routine_stopped_by_its_run`). Whether
  a run is held has one answer, `routine_states.run_fence` (and its SQL, `run_fence_sql`), which
  the scheduler (`routines.blocked`), the queue count, Continue and Try again all read. An Open
  item's check is no routine: its item's Next check starts a Wake-up when due
  (`proactive.next_check_wakes`, `docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md`), or
  a Comeback in the chat that opened the item
  (`docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md`).
  The check routines of the release before stay switched off until a later release deletes them;
  Resume of one whose item isn't tracked (`routine.set` on) is the item's own Resume
  (`open_item_checks.untracked_item`, `next_checks.resume`).

Routine definitions live in `atlas.store.routines`; their cron/DST calculation is
`atlas.proactive.schedules` and `scheduler.tick` admits durable tasks in the API. A routine keeps
the user's time zone unless the user named another (`follows_rep`): each tick moves a following
routine's clock to the user's zone when it moved, its next run with it unless already due; a
one-off keeps its moment (`docs/adr/2026-10-12-the-reps-clock-follows-their-computer.md`).
A routine's timing (`routines.timing`, `early_minutes`, `late_minutes`; `store.routines.Timing`)
says when its run starts around its time (`next_at`, which stays the scheduled time):
exact at it; flexible at a moment from `early_minutes` before to `late_minutes` after,
`schedules.starts_at` picking it from a hash of the routine's id and that time, so every tick
agrees and runs spread out, with the window never more than half the time to the runs either
side (each side at most a quarter). A run that starts early moves the next run on from its time.
Routines saved before timing have none and run exact, as they did; `UpdateRoutine` saves a new
routine flexible (15 minutes each way) and a dated one-off exact.
The independent `atlas worker` claims `atlas.store.jobs` rows; no built-in kind is left.

Routine suggestions are a fixed catalogue in `atlas.store.routine_suggestions`, each with an
evidence check over the Rolodex's pages (deals, their close dates, `relationship`, `last_touch`,
`waiting_on_user`, `owes`), the calendar Atlas read (`meetings`), the connections and the user's
own routines (no network, no model), and the user's dismissals and added routines in
`routine_suggestions`; the API's `routine.suggestion_add` saves one directly, the user's Add being
their ask. A check returns what it found (`Found`): its sentence, the Rolodex pages it names
(`subjects`, three at most) and what is at stake (`figure`, the largest open deal behind it with
an amount, from `store.worth`), none of either where it has none in hand (a colleague's one-on-one,
a money app); `routine.suggestions` sends both. Days since a last touch count to the user's own
day, as a close date's days do. Renewals closing soon finds open Save deals whose
close date is within `CLOSING_DAYS` (60) of the user's own day (their time zone); Weekly money
read every connected money app (every finance provider but Link, switched on) that no routine of
the user's names as a whole word spelled as the app spells it ("ramp up" reads no Ramp), in its
name or instruction. Each suggestion's instruction is written
by the writing-routines recipe, ending with who gets the result and where, then what happens when
nothing is new.

Routines saved before the routine rework are rewritten once into the four fields
(`api.routine_rewrites`, the engine's `routine_rewrites` loop): `202610291800_routine_rewrites.sql`
lists every non-deleted routine but the built-in briefs in `routine_rewrites` (no model runs in a
migration), and the loop has the side model rewrite each by the writing-routines skill (strict
output: name, instruction, the trigger fields, end date) and saves it through `save_definition`
(a new revision; memory resets when its scope changed), switched on or off as it was. Its timing
never moves: a schedule or one-off keeps its trigger, an app event takes only the rewrite's from
and about filters when they make a valid trigger of the same app and account, and an end date is
never dropped. A failed rewrite leaves the routine as it was, logged, tried again on a later pass
up to `store.routine_rewrites.MOST_TRIES` times; a settled one is never rewritten again.

A routine's description (`routines.description`) is what it does said to the user, the only words
the app shows of it besides its name and timing; the instruction is Atlas's own and the app never
shows it (.scratch/verification-2026-11-03/issues/73-routine-cards-in-the-users-words.md).
`UpdateRoutine` takes it as `description` (Routines' sentence reader writes one, a suggestion's Add
uses the card's words); a save that gives none keeps the routine's while the instruction stays and
clears it when the instruction changed (`store.routines.save`). A routine with none, a built-in
brief, a deleted routine and an Open item's check aside, has one written once by the side model as
the engine runs (`api.routine_descriptions`, the `routine_descriptions` loop; its migration only
adds the columns), kept only on the revision it was written from, tried at most
`store.routine_descriptions.MOST_TRIES` times until the instruction changes (a pass nobody could
call the model on, a guest's used-up Model allowance or on the own-key Plan no working key,
isn't a try). `routine.read` with a
`routine_id` reads Edit's sentence (the description and timing) as the change to that saved
routine, starting from its instruction. `RoutineView.run_words` gives each run's own words: the
heading its card was given (none while it keeps the routine's name) and its card's words or result.

Routines save with no yes (docs/adr/2026-10-29-routines-save-without-a-yes.md): `UpdateRoutine`
in chat, Compose, a card's discussion and every run of Atlas's own creates, reads and changes
them once the run loaded the `writing-routines` skill (`tasks.read_skill`), and each conversation
keeps the routines it saved or changed for their Routine cards (`store.routine_cards`,
`routine.cards`). A run changes or ends its own routine with no card, carrying on to its result
(the calling run and its Subagents are `keeping` through delete, pause and save). There is no
routine proposal any more; `routine_proposals` stays, untouched, only for the release before
(migration `202610291700` settles only the work a stuck Apply card held). A run an outside message started
(`observations.woken_by_an_outside_message`: an email, a Slack, Teams or Google Chat message, a
text, a Linear issue's change or a webhook's post the user didn't write, `from_user`; a routine's
run a GitHub or Linear delivery started or joined, `observations.OUTSIDE_DELIVERIES`; or a turn of
Atlas's own GitHub's news started, `github_events.woke_atlas`) has each routine change held on a
`tool.action` card, Allow or Deny (`tools/routines.held_card`), and allowing it makes the
exact call through the approval desk's routine controls. Execution cards retain title/date,
accepted-definition snapshots and scoped discussion relationships; published files are existing
Profile-owned copies. Migration backfill exposes retained older routine runs without rerunning them.

## Routine memory and monitoring

See `docs/specs/2026-10-11-routine-memory-and-monitoring.md`. All routines receive scoped memory
through scheduler admission; `UpdateRoutineProgress` is available only to the owning root proactive
execution. Transactional successful completion commits staged progress; failure/Stop retains
unfinished evidence. Explicit monitoring settings travel through the shared proposal contract.
A schedule may also watch a mailbox (`MailWatch`: a Gmail or Outlook connection and whom the
mail must be from, `sent_by` read by code as an email event's is): the newest messages received
from them are the snapshot, never mail the user sends (Atlas's sends from their mailbox among it),
so a run with no new mail from them finishes quiet with no model call. A schedule may watch the
web for a topic (`WebWatch`, a Web watch): each run resumes the watch's Perplexity monitor
(`integrations.perplexity_monitors`, kept per watch in `store.web_monitors`), runs it once and
pauses it again, and the newest findings it turned up are the snapshot
(`docs/adr/2026-11-25-a-routine-watches-the-web-through-perplexity-monitors-it-runs-itself.md`).
Each kind of watch is
one row of `api.routine_watches.WATCH_KINDS` (how it is read, named in the change message and
checked on save); a new kind is its contract model, a row there and its name in
`tools.routines.TRIGGER_TYPES`.
Fresh public-page comparisons run asynchronously before model dispatch, with separate observed
and handled snapshots; a change reaches the run as Atlas's own message with both check times
(`api/research_observation_context.py`). Quiet completed checks remain in routine history and
omit default Approvals cards/notifications; failures, questions and deliverables remain visible.

**A routine's run** (`proactive/scheduler.py`, `.scratch/instructions-rewrite/issues/07-routines.md`)
reads its routine once, as the routine block in its session context
(`proactive/routine_block.py`, "# This routine": its four fields, who set it up from
`routines.made_by`, when it runs (an email or Slack routine's from and about filters with it)
and its instruction, which says what each run delivers and when it is finished; no tools,
accounts or change boundary). Its first message is built once, when it starts (`scheduler.first_message`, called by
`task_recovery` where the run is taken up): why it started (`routine_run_starts`, kept at
admission: due at its slot, a watched source changed, Run now; an occurrence Atlas no longer
makes, such as the retired 8pm pass's `reconcile:` or a round's upkeep's `rearm:`, says why as it
was made or that Atlas started it itself, never that the user asked), for a
routine asked for in a chat that chat's id (`routines.asked_in`), which the run opens with
`SearchPastChats` only when it needs earlier detail (a pointer, never the chat), the change
that started it, what earlier runs recorded as of then (saying when it was shortened) and, for a
check routine's run of the release before still in flight, the item's sources
(`open_item_checks.source_context`); a retried or resumed run keeps it. Admission (`scheduler.enqueue`) gives each routine its own room: a timed occurrence
or Run now waits while the routine has an unfinished run (`routines.active`, a direct query over
its runs and their tasks, however many skipped occurrences follow it): a schedule's occurrence is
skipped ("The previous occurrence is still active."), a one-off stays due and runs at the first
tick after that run ends, as it does while the queue is full; a change starts a run
only when none started by a change is still waiting to begin, and otherwise joins that one
(`routines.attach`, `routine_run_changes`, status `attached`), whose first message lists the
joined changes up to 12,000 characters and says how many more there were. So a burst for one
routine holds one waiting run beside the one at work, never a queue place per change, and its
Observations all point at that run; runs of one routine still never overlap (`routines.blocked`),
and a run a change started begins no sooner than `routines.RUNS_APART_SECONDS` (5 minutes) after
the routine's run before it started (`routines.too_soon`).
When the computer Atlas runs on wakes from sleep, as its kernel counted it, the Wake catch-up
(`api.wake_catch_up`, a pass step before the scheduler's) keeps the sleep with each routine whose
runs fell due meanwhile and how many (`scheduler.is_due`, `scheduler.runs_due`), the Round slot
current then and every source reader `source_catch_up.wake_all` woke to read on from its cursor.
The scheduler then catches up once per routine: the latest run whose start has come, the earlier
ones passed unrun, or a missed-run card past its catch-up window that says the computer was asleep
(`missed_runs.ASLEEP`); a stuck routine's run is skipped saying so. Only runs that came due after
the sleep began count; without a sleep the scheduler takes the next run as it is. The Round runs
only the current slot and marks those passed asleep missed. What Atlas did's record
(`store.trail_sleeps`) reads where each stands from the work itself, "Catching up" until nothing
is left to happen (docs/adr/2026-12-01-atlas-catches-up-after-the-kernel-counts-a-sleep.md).
A routine is four fields: name, instruction, trigger (a schedule with the public pages and feeds
it watches, a one-off time, an app event, or GitHub's events) and an optional end date
(`.scratch/routines-rework/issues/04-routine-is-four-fields.md`); its inherited limits never enter
task authority (the Task note's `inherited_scope` carries them). Its tools are never narrowed to what it
listed (docs/adr/2026-10-29-routine-runs-get-chats-tools.md): a saved routine's run uses the
`routine` toolset (chat's, less `toolsets.NEEDS_THE_USER_THERE` and `ReadRoutineSource`, with its run
controls), a check routine's run of the release before `proactive`. A saved routine's run (its kind, `routine_run`) is
also told, among its run sections on the chat's prompt (`prompt._routine_firing`), that it is the
user's routine firing,
not the user typing; to load a skill its instruction names with `Skill`; that tool names
or arguments in the instruction may be out of date, so to look them up fresh; to stay quiet unless
the instruction or what it found calls for a result; and where its chat and deliveries are read.
`UpdateRoutineProgress` `delivered` reads the full text of what the routine delivered over the past 7
days, newest first (`store.routine_deliveries`: its cards that came in front of the user, by
`shown_at`); a quiet run delivered
nothing. A card's discussion
(`execution.ask`) is the user's own conversation: the `discussion` toolset (with `UpdateRoutine` and
UpdateBriefNotes; `brief_discussion` on a brief's card, which
also defines UpdateBriefNotes and UpdateSkill) and the Chat surface (`Agent.run(surface="chat")`, kept as
`sessions.surface`).

## Reusing completed chat work

See `docs/specs/2026-10-11-chat-task-to-routine.md` (its recipes are gone: a routine is four
fields, `.scratch/routines-rework/issues/04-routine-is-four-fields.md`). Root chat has a bounded
`ReadRoutineSource` read of completed root tasks in that chat; ambiguous reads return candidates for
clarification. Recorded source choices, results and retained-file previews are historical
evidence, never inputs: what to gather fresh each run and how to present it go into the routine's
instruction (`UpdateRoutine`). Instruction edits reset memory, timing/title edits preserve it.

## Automatic routines (2026-10-13)

See `docs/adr/2026-10-13-atlas-schedules-routines-from-any-work.md` and
`.scratch/atlas-self-scheduling/spec.md`. `UpdateRoutine`'s create with a `goal`
(`routine_scheduling`) saves goal-bounded future work from chat, Compose, routines, events and
narrowed subagents; outside the user's own conversations every create needs one. The gate before
acting and ownership fences still apply; model arguments cannot select an authority source. A
run moves its own goal's next check with `UpdateRoutine` update (a one-off that ran, given a new `at`,
runs again then) and ends it with delete, which stops the goal's derived routines; inherited
deadlines still constrain changes.

A watch that ends is its Open item, never also a routine (`api/one_watch.py`): beside the item
the run holds, a routine on a repeating schedule or an app's events is a watch when its saved
fields say so (it waits on an app's events or a watched mailbox, it ends by `ends_at` or a
"Finished when:" line, or its schedule looks more than once a day), and when it names the item
by id or its words name it, `UpdateRoutine` refuses it; opening the item after such a routine the same run saved is refused by `UpdateOpenItems`. A
report (set times, once a day or less, no end) is saved whatever it is about, the item's own
deal included, and so is a watch of something else. GitHub's events, a watched page, feed or Hacker News item and a one-off look
still get their routine (docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md).

Origins and scope survive chat deletion. Same-dispatch recovery is separate from conservative
subject/instruction/trigger/end-date matching; reuse retains all origin links and intersects their
limits. Stop cancels same-goal derived work transitively; successful completion preserves it.
Pause fences derived work, resume skips expired slots, and stopped goals require new user direction.
Material user edits detach obsolete derivation links and reset scope; timing/title edits keep memory.

Occurrence identities persist privately at admission. A run says itself whether it is quiet
(the structured UpdateRoutineProgress outcome; a Wake-up, an Open item's check among them, starts
quiet), from what its
instruction asks for. Reminders, requested deliverables, questions, published results/actions and
meaningful failures surface the same occurrence on Approvals. Temporary reads retry durably with bounded backoff, at most
`routine_recovery.MOST_RETRIES` times a run, staged by the engine's own source reads
(`routine_recovery.defer`); unchanged work and recoverable retries send no notice. Once retrying
can't help (used up, or the next try after the routine's end date) the read's failure reaches the
run, which shows it. Research can precede a separately persisted card-delivery time. The
Routines details expose reason, origins, end constraints and Stop. Live-model and server acceptance
are tracked separately from scripted behavior evidence in the feature verification document.
