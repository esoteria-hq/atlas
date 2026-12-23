# Routines

Routine configuration and results, routine suggestions, routine memory and monitoring, reusing a chat's work and teaching, automatic routines, event routines and custom workflows, and Routine Delete. Moved from `atlas/api/AGENTS.md`.

## Routine configuration and results

Saved routines whose change selectors name removed sources pause before scheduler dispatch
(`retired_routine_sources.py`, task recovery upkeep). One routine-owned watched Stuck card asks
the user to choose a set time in Routines or its discussion; Atlas chooses no replacement timing.
The card never runs a model. Restart and Try again keep that same card, and a valid replacement
definition or deletion settles it. Re-enabling a retired trigger is refused; saving a valid,
enabled replacement clears its pause fence before new work executes.

Routines save with no yes (docs/adr/2026-10-29-routines-save-without-a-yes.md). `UpdateRoutine`
(`routine_tool.py`, through `routine_chat`) creates, reads (`get`; no id lists them with the
connected accounts and built-in sources), updates, pauses, resumes and deletes them in the user's
chat, Compose, a card's discussion and every run of Atlas's own (a routine's run, a wake-up, a
round, an Open item's check, a brief, a Subagent); its `run` starts a run now, as Routines' Run now
(`routine.run`) does, only in the user's own conversations (`routine_tool.the_users_own`). The
actions are `routine_tool.RoutineAction`, each with its handler and its done message. Create and
update are refused, naming the skill, unless the task loaded `writing-routines` with `Skill`
(`tasks.read_skill`); unknown arguments are refused. A new routine starts as its trigger has it
(`routine_triggers.starts_on`: a webhook's alone stays off until its signed test), for the tool and
for `routine.save` with no `enabled`, and an update keeps the routine's switch, its trigger when it names no timing and its zone when it names
none, and a one-off that already ran, given a new `at`, runs again then; a schedule's
`next_run` brings its next run earlier once (at least `RUNS_APART_SECONDS` from now, before the
run it would have had: `routine_tool._earlier_run`, checked before saving any changes), which is how a run looks again sooner after
a passing failure, the runs after it keeping the schedule. With `goal`, the routine
is Atlas's own follow-up: a one-off, or one with `ends_at` or a "Finished when:" line (its
completion condition), saved and reused through `routine_scheduling.schedule`; outside the user's
own conversations (`routine_tool.the_users_own`) every create needs a goal. Who edits such a
routine decides whose it is (`routine_edits.synchronize`, `save_definition(by_the_user=)`): the
user's own edit of what it does (Routines' Save, an update in their chat, Compose or a card's
discussion) makes it their goal, its origins inactive and its Open item untied; Atlas's edit (an
update from any other run, the one-off rewrite of saved routines) keeps its goal, origins, Open
item, timing ownership and state, its completion condition taken from a new "Finished when:"
line or kept, and a schedule must still end. A run that deletes,
pauses or saves its own routine carries on to its result: the calling run and its Subagents are
`keeping` through `routines.delete`, `routines.change`, `save_definition`, `event_choices.fence`
and `routine_automation.stop_occurrences`/`pause_tree`/`stop_tree` (an Open item closed from a
run of a routine tied to it stops that routine and its other runs: `open_item_routines.stop_for`).
A run an outside message, GitHub or Linear started
(`store.observations.woken_by_an_outside_message`) has each create, update, pause, resume and
delete checked and then held as a `tool.action` card (`action_review.propose`, drawn by
`tools/routines.held_card`: Allow and Deny, `ApprovalCard.no_word`), never applied until the
user allows it, when the approval desk makes exactly that call (its review context carries the
routine controls; `routine_scheduling.schedule` takes a reviewed call after its run ended). Each routine the tool saved or changed is recorded for its Routine
card in that conversation (`store.routine_cards`, `routine.cards`). A create in a chat remembers
that chat (`routines.ask_in`), as a goal's routine remembers the chat whose run scheduled it,
for its runs to open; nothing they find is told there. `routine.save` is the Routines
page's Save, the same save with no yes. There is no routine proposal or `routine.confirm` any
more; `routine_proposals` stays only for the release before. A definition's `timezone` is the zone the user named; null keeps the user's time zone
(`schedules.clock_zone`), and the saved routine `follows_rep`. A one-off the model words as a
local time (`routine.read`'s reading, `UpdateRoutine`'s `at`) is made its moment in that zone by
`schedules.one_off_at` before anything checks it: the model does no clock arithmetic.
`routine_readiness` checks cached dependencies and that a schedule's runs fall at least 5 minutes
apart (`store.routines.RUNS_APART_SECONDS`), a watching one's at least `research_poll_seconds`; an
update giving a one-off a new `at` sets it at least that long after its last run started
(`routine_tool._apart_from_its_last_run`, `routines.last_started`), and a run a change started
waits to begin until that long after the routine's run before it started (`routines.too_soon`,
held by `task_recovery`), further changes joining it meanwhile; `routine_guard` rechecks the admitted
snapshot during recovery after uncertain effects are reconciled. Missing access makes the card
stuck (`routine_guard.stuck`): Connect when an account the work reads isn't connected (it carries
on once connected), else Try again, which checks again; never a question. A routine's run whose
account (its event's) needs reconnecting instead waits with no card of its own
(`store.lost_access.wait_for`, `docs/guides/api/source-observation.md`). Only what
the user alone can give is asked, in their own words (`routine_guard.ask`: expired webhook
evidence). What a routine reads is a connection or a built-in source
(`harness.routine_reading.BUILT_IN_SOURCES`: the Rolodex, Atlas's own, read with its tools and no
connection); `routine.read`'s model and `UpdateRoutine`'s `get` are shown both, so a Rolodex routine
never asks to connect anything. `routine_chat` is an opaque ToolContext port bound by app.py. `executions` reads card
families and admits scoped result discussions with retained evidence: the user's own
conversation, on the `discussion` toolset and the Chat surface, its run attached as Atlas's with
its time, how it ended and what was cut; `routine_chat` allows `UpdateRoutine` there as in
chat and Compose. `routine.read` pastes the writing-routines skill into the sentence reader
(`tools.skills.instructions_of`), so the page's draft follows the recipe a chat's save does. The
reader names the apps the routine's runs must reach (`needs`: an app's provider id, or `email` or
`calendar` for any mail or calendar app), and code, not the reader's judgment, sets the draft's
problem when one has no connection (`routine_needs.not_connected`), so Save stays off. A brief's discussion uses `brief_discussion` and its own instructions: a lasting change to
that kind of brief is the user's own version of its skill (`UpdateSkill`), a one-off is not, and
which meetings get one is `UpdateBriefNotes`' set_meetings switch, and whether a write-up brings
its Deal update its set_crm switch. Pydantic descriptors are
contracts/routines.py, executions.py and routine_handlers.py. Alerts carry exact execution ids.
`routine.set` on undoes a Stop on a routine that is not an automated goal: it clears its stopped
control and gives a scheduled routine its next run (`tests/api/test_routine_switch.py`).
`routine.set` on a check routine of the release before while its item isn't tracked resumes the
item as its card's Resume does, its Next check now (`next_checks.resume`).
`RoutineView.ended` says why switching one on can't make it run again (`routines.ended`, the
same rule `routine.set` refuses by): `finished` for a one-off that ran, `ended` for a goal that
stopped, expired or completed; the refusal names what to do instead.

Routine suggestions (`routine_suggestions.py`): `routine.suggestions` reads the fixed catalogue
in `store.routine_suggestions`, each shown only while its evidence check over the user's work
(the Rolodex's pages: deals, prospects and clients, last touches, who waits on the user and what
they owe; the calendar Atlas read; connections; the pages the user's routines watch; the Open
items) returns its sentence, no
equivalent routine exists and it wasn't dismissed in the last 30 days. Each template belongs to
one work area, sent as `area`, which an area page's `Atlas noticed` shows it under; given an
`area`, the read returns only that area's. Before it checks, the read lists the selected
calendar's coming days into the meetings Atlas keeps (`calendar_ahead.py`), which the brief
loop lists only two days ahead: at most once an hour per calendar connection, waiting at most 5 s
(measured 2026-12-06: about 9 ms of the engine's own work for 25 meetings, besides the provider's
round trip), and a listing that failed isn't tried again within the hour. One listing of a
calendar goes at a time, run beside the read: every read wanting it (suggestions, templates,
Coming up) waits on that one, a read that stops waiting at its cap leaves it going, and its hour
starts when it ends, so its meetings are there for the next read.
Sales' Replies I owe counts people the user works with and people no one labelled yet (no
relationship, or `unsure`) who wrote last and have waited one to fourteen days, never colleagues,
pitches, vendors, personal contacts or people left out. Sales' Customer check-ins holds while a
client was last in touch 30 days ago or more. Operations' Week ahead holds while the next seven
days hold three or more meetings with someone outside the user's company; Brief before every
external meeting holds while pre-meeting briefs are off and one such meeting is ahead. Each names
the people it found (its `subjects`, three at most, for their faces), the count, and the largest
open deal behind them (`figure`). Marketing's Weekly competitor brief holds while a
company the user labelled a competitor in the Rolodex has a site (its `domains` or `website`) that
no page a routine of the user's watches is on. Operations'
Overdue tasks holds while 3 or more open Open items are past their `deadline` and the user hasn't
stopped tracking them. Each suggestion also carries the `instruction` its Add saves (the
sentence Change it first opens the composer with), its cron `schedule`, and `next_at`, when a
routine saved now first runs in the user's zone (`schedules.next_run` over `clock_zone`, as a
saved schedule routine's). All three are null for one that `turns_on` a built-in: brief settings
hold its timing and its personal skill its workflow. `routine.suggestion_add` is the user's ask:
it saves the template through `routine.save`, with any `name`, `instruction`, `description` or
`trigger` the user changed in the composer (checked as `routine.save` checks them; the card's
description is kept only while the instruction and trigger are, else one is written), and records
the routine that stands for it, whose runs then take the suggestion's area
(`work_area_rules.routine_area`) under whatever name; its answer is viewed after that, so it says
the area. One whose `turns_on` names a built-in
(`brief:pre`) switches that on through `brief.configure` instead, and refuses changed words. An
equivalent routine refuses it. `routine.suggestion_dismiss` and `_restore` hide and bring one
back.

Routine templates (`routine_templates.py`): `routine.templates` lists the routines to start from
in `store.routine_templates`, the composer's Templates and the page's Ideas that fit your apps,
each with its `description`, its `instruction` (the sentence the composer opens with, when it
runs said in front) and its cron `schedule`. One Atlas also suggests is that suggestion's name,
schedule and instruction, so a picked template saved under its name holds the suggestion back,
and it carries the live `suggestion` while its evidence holds (the same read as
`routine.suggestions`); Deals gone quiet carries Deals gone cold's, the same work under another
id (`suggested_as`). `done_by` names Atlas's own routine that does a template's work (`brief:pre`
for Meeting prep), which the page's Ideas leave it out for while it is on. `needs` names the apps its runs read or change in `routine_needs`' words:
an app's id, or `email`, `calendar` or `crm` for any app that holds those. `fits` is true when
each is connected, as `routine.save` checks a routine's needs, and `uses` names them for the
user ("Calendar, Gmail"): each need by the connected app serving it, mail by Gmail or Outlook,
else by what it is (`Email`, `CRM`); null when it needs no app.

Coming up (`routine_upcoming.py`): `routine.upcoming { days }` (1 to 14, today first; more is
refused) answers what runs in the user's next days, grouped by their local date in `timezone`
and earliest first; a day with nothing is left out. It lists each run of the user's routines that
are on and not stuck, from the `next_at` the scheduler holds and on by their cron (`next_run`),
until their end date; each morning brief, every day weekends included, at its time in the user's
zone (`brief_delivery.morning_slot`, none while the zone is unknown); and each pre-meeting brief,
one per meeting of the selected calendar, at the time the brief loop writes it
(`brief_delivery.pre_brief_at`, the one rule both use: accepted, not all-day, not left out by
which meetings get one, not briefed yet, at the user's `pre_lead`). Its calendar read runs a day
past the last day, as a meeting just after may be briefed the day before. It is the
suggestions' listing (`calendar_ahead.py`), reused for five minutes while the meetings Atlas keeps
for those days stay as it left them (the Calendar's own look keeps a change it sees), and waited
on at most 5 s; when that read fails or runs out of time, `calendar_unread` is true and no
pre-meeting brief is listed, so Coming up says so rather than showing a week without briefs.
pages.changed names `upcoming` when its meetings, the brief settings or the routines' runs to
come change (`routine_upcoming.rests_on`). Each run names its
routine (`routine_id`, `name`) and its `kind` (`routine`, `morning`, `pre_meeting`), and a
pre-meeting brief its `meeting` (`id`, `title`). A routine an app's event starts is left out: it
has no time to put under a day, and its row on Routines already says when it runs. One routine
lists at most four runs a day (`RUNS_A_DAY`); a day's `more_of` names the routines it cut, so one
every five minutes neither buries the day nor takes seconds to list
(`tests/api/test_routine_upcoming.py`, `test_first_read_budgets.py`).

## Routine memory and monitoring

See `docs/specs/2026-10-11-routine-memory-and-monitoring.md`. All routines receive scoped memory
through scheduler admission and a first message built when the run starts
(`scheduler.first_message`, from `task_recovery`); `UpdateRoutineProgress` is available only to the owning root proactive
execution. Transactional successful completion commits staged progress; failure/Stop retains
unfinished evidence. Explicit monitoring settings travel through the shared proposal contract.
Fresh public-page comparisons run asynchronously before model dispatch, with separate observed
and handled snapshots. Quiet completed checks remain in routine history and omit default
Approvals cards/notifications; failures, questions and deliverables remain visible.

## Reusing completed chat work

See `docs/specs/2026-10-11-chat-task-to-routine.md` (its recipes are gone: a routine is four
fields). Root chat has a bounded `ReadRoutineSource` read of completed root tasks in that chat;
ambiguous reads return candidates for clarification. Recorded source choices, results and
retained-file previews are historical evidence, never inputs: what to gather fresh each run and
how to present it go into the routine's instruction. A run of the user's routine changes that
routine itself with `UpdateRoutine` (above). Shared cards/details show the recipe; edits preserve accepted origins
after chat deletion. Material recipe edits reset memory, cadence/title edits preserve it.

- `teaching.py` owns `teaching.start` (no goal needed), `.get`, `.list`, `.finish` (Stop
  recording: the cloud computer publishes the video to `~/teach-sessions/<name>/`; then, once,
  the user's message `LEARN` goes in the demonstration's chat and Atlas's turn starts with the
  folder in a note for the model alone (`model_text`); an empty recording fails with no message,
  a chat still working is refused with the recording kept) and `.cancel` (Discard recording).
  `teaching_processor.py` follows recordings: one that ends by itself (ten minutes, restart, task
  change) is kept `captured` for Stop or Discard, one whose task went is discarded, and deletion
  is retried. `store/demonstrations.py` keeps the fenced states; its draft, save and test columns
  are no longer written. Rows from the old drafting flow are discarded as found. Retained reads
  and cleanup never wake a sleeping computer; recovery explicitly finishes an old recording.

Teaching lists return metadata without drafts or screenshot bytes. Opening a demonstration
loads its bounded content, so Skills polling cannot resend every retained screenshot package.

## Automatic routines (2026-10-13)

See `docs/adr/2026-10-13-atlas-schedules-routines-from-any-work.md`. `UpdateRoutine` with a goal saves goal-bounded future
work through the shared engine tool port from chat, Compose, routines, events and narrowed
subagents. RequestScope and ownership fences still apply; model arguments cannot select an
authority source. A run moves its own goal's next check with `UpdateRoutine` update and ends the goal
with delete; quiet retries of a passing read failure are the engine's own
(`routine_recovery.defer`). Inherited deadlines constrain changes. Explicitly
requested recurring cron stays recurring without an invented monitoring horizon; only inferred
recurrence without an end constraint becomes one useful check.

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
the routine and finishes.
Documents' reads (briefs, chat documents, routine reports, each for its window) are in
`docs/guides/engine/documents.md`. Brief settings use the same pause/resume controls. Explicitly requested brief editions and rewrites
keep independent future-work authority; disabling automatic briefs does not cancel those goals.

Occurrence identities persist privately at admission. A run says itself whether it is quiet
(the structured UpdateRoutineProgress outcome; an Open item's check starts quiet), from what its
instruction asks for. Reminders, requested deliverables, questions, published results/actions and
meaningful failures surface the same occurrence on Approvals. Temporary reads retry durably with bounded backoff; unchanged work and recoverable
retries send no notice. Research can precede a separately persisted card-delivery time; a held
result is delivered at once when its routine pauses, stops or expires
(`execution_cards.deliver_due`). The
Routines details expose reason, origins, end constraints and Stop. Live-model and server acceptance
are tracked separately from scripted behavior evidence in the feature verification document.

## Event routines and custom workflows

Event routines select a typed source/account/resource/event-kind/goal and can be clockless, but
only on an app that tells Atlas of a change (Gmail, Google Calendar and Drive, Outlook, OneDrive,
Teams, Slack, Linear); `routine_readiness` refuses any other source and says to run it at a set
time. `routine_event_coverage` fences enabled selectors to current installed source resources;
a whole-Drive binding covers an exact file selector and each changed file is reread under it,
and a derived routine's selectors are narrowed against its origin's (`narrow`). Receipt ownership
is captured once in `store.event_ownership`, including paused matches. An email or Slack
routine's `sent_by` and `about` ride on its match until
`routine_filters` checks them in source admission, sender by code and topic by one side call
(`INSTRUCTIONS`, fail-open once sender checks pass); Slack callbacks and startup catchup retain
the changed message timestamp so filters read that message even after newer replies arrive.
An unavailable topic check keeps any sender authentication and sender match already read; a match
they turn away is dropped before dispatch. A message whose sender can't be read passes no filter
that needs it, and isn't turned away while a later read could tell: its filters stay unchecked, so
no routine and no ambient work takes it. A signed-out account is waited for however long that
takes; any other failed read is tried again after a minute, then after as long again as it has
waited, for an hour (`_READ_AGAIN_FOR`), and then the routines that need the sender lose it to
those left or to ambient work. A message that is gone settles at once. `event_dispatch` admits
only current accepted revisions through the normal scheduler; conflicts ask a card choice.
`event_choices` admits a fresh scoped task and maps its communication to the original card,
leaving the configuration task's frozen prompt and authority intact. Stop/edit/delete never
turn an owned receipt into unexpected ambient work. See
`docs/adr/2026-10-15-event-workflows-own-receipts-before-admission.md`.

Custom workflow setup/list/rotation/history use typed authenticated RPC methods and the existing
Routines sheet. The exact POST callback verifies protected HMAC, freshness, bounded scalar schema
and delivery-ID replay before receipt. Replay is per secret generation (receipt key route,
generation and delivery ID); `store/custom_webhook_receipts.py` prunes receipts past the 600 s
replay window, keeping each route's latest 20 and the newest of each generation. Signed tests
while disabled are proof for the current secret generation; no test dispatches a model. Once
the workflow has been switched on for that generation (`custom_webhooks.arm`), a delivery while
it is paused is held and runs on resume. Secrets are transient UI setup data and private
binding files, never history/model evidence. Expired ephemeral evidence asks a card repair once;
an authenticated answer resumes investigation while current evidence remains required.

## Routine Delete

Routine Delete soft-deletes its definition while retaining the original enabled switch, next
run and private webhook binding for Undo. The callback rejects a deleted routine before recording
any delivery. Delete cancels outstanding occurrence families and derived routines, ends stuck
cards and delivers held results at once; Restore only unhides the definition and never
revives canceled tasks. Stop still removes a webhook's private binding.

## Teaching's tests

Teaching test instructions resolve discoverable capabilities before claiming a tool is unavailable.
Generated skills describe reusable actions in ordinary language rather than pinning internal tool names.
