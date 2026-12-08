# Routines

The Routines page, routine cards, routine memory and monitoring, reusing a chat's work and routines Atlas schedules itself. Moved from `desktop/AGENTS.md`.

- Routines (`app/routines/`): the user's own routines as cards (`RoutineCards.tsx`; their ⋯ menu
  and Delete's question in `RoutineRows.tsx`), Atlas's suggestions above them, and the built-in
  routines as one line under the month's total, their switches behind Manage (`RoutineSheets.tsx`,
  with a routine's runs). The Morning brief's row carries the brief's own switch and its time,
  saved with Save (`MorningBrief.tsx`: `sources.setMorningBrief`,
  `setMorningTime`, the brief's settings the built-in routine reads); with no such row, they stand
  as a small Morning brief group at the page's top. Under its name the row says what holds it
  (`useMorningBriefLine`): its settings couldn't be read (Try again stands in for its keys), Atlas
  needs the user's time zone before it can run, or changing it waits until Atlas answers. The
  pre-meeting brief's row has Change when (how long before: 15, 30 or 60 minutes or the day before
  a first outside meeting; and every meeting or only those with someone outside) and the
  post-meeting brief's Change what (which meetings get a write-up), each a menu that saves at once
  through `configureBriefs` (`brief.configure`) and then reads the settings and the routines again,
  so the row's words, written by the engine from the settings, follow (`BriefChanges.tsx`; none
  while the settings can't be read). Coming up and the summary line's "next is" read
  `routine.upcoming {days: 7}` (`upcomingRuns`, `useUpcoming`): the runs under the user's day, a
  pre-meeting brief named by its meeting (`Brief: Acme renewal`), and a quiet line when Atlas
  couldn't read the calendar (`calendar_unread`) rather than a week without briefs. The summary's
  next is the first of the user's own runs listed; until that read lands, the soonest next run of
  their routines that are on, where the engine's list starts. Every change on the page, a brief
  setting and the morning time read it again. A routine's schedule and runs in words are
  `routine-words.ts` (tested on their own); New routine and Edit read a sentence through
  `readRoutine` once the user pauses, and templates use that same source-aware reading. The
  templates are the engine's (`routine.templates` through `routineTemplates`; their words live in
  `atlas/store/routine_templates.py`): the say box's + menu, its four Start from chips (the first
  four), New routine's Templates tab and Ideas that fit your apps all read that one list, and the
  desktop keeps only each one's mark. The lists show each by its short `description`, never its
  sentence, which picking it hands to Atlas; while Atlas suggests it, New routine's Templates tab
  shows that suggestion's evidence in its place. Ideas lists only the templates whose apps are
  connected (`fits`), not live as a suggestion, not done by one of Atlas's own that is on
  (`doneBy`: Meeting prep while the pre-meeting brief is on, which the + menu still lists) and
  not already one of the user's routines by name, each with the apps it `uses`. A picked template keeps its own name (the user's to
  change), not the reading's: one Atlas also suggests goes by the suggestion's name, so saving it
  hides that suggestion. **Change it first** opens on the suggestion's words and cadence unless
  you have unsaved changes to that suggestion. **Cancel** keeps your words without creating a
  routine. Reopening the same suggestion, even after reloading, does not ask Atlas to read it.
  On reopen the form only shows a usable preview for the current words. It does not bring back a
  one-off time that has passed or a reading with a problem. If there is no preview, change the words
  or press **Read it again**. Other suggestions open on their own words. Saving still uses
  `routine.suggestion_add` and keeps the suggestion's area.
  Off or On shows at once and holds until Atlas's fresh read lands; every change, Run now and
  Undo live in `use-routine-changes.ts`. A routine shows its name, what it does in the user's
  words (`RoutineView.description`, `Routine.does`), how often and when next (`howOften` in
  `routine-words.ts`) and its end date, never the instruction Atlas keeps for its runs: its card says
  the description in two lines at most and one last-run line (`lastRunWords`); its panel
  (`RoutineRuns`) lists its runs as rows (`runRows`: a dot, plum for a run that found something, ink
  for one waiting for the user, grey for nothing new; the time in bold; a short outcome from the
  run's own words, `RoutineView.run_words` (`routine.list` with `run_results: false`: the words come
  once); two lines, a cut row opening in place), with Review
  only on a run that left something on Needs you (`use-run-reviews.ts`, read from `needsOf`) and
  Open the brief on a brief's run, and Run it now, Edit, Pause and Delete at its foot. Edit starts
  from the description and Atlas reads the change against the saved routine (`readRoutine` with
  its id); built-in draft switches retain their own behavior.

## Routine cards

A routine Atlas saved or changed in a conversation shows no card there (the user, 2026-11-06,
`docs/adr/2026-11-06-cards-say-each-thing-once.md`): Atlas's own words confirm it, without telling
the user how to change it, and Routines shows it with its controls; saving needs no yes. The
engine's `routine.cards` is no longer read. New routine and Edit on Routines save at once on Create or Save changes
(`routine.save` through `saveRoutine`; an edit keeps the routine on or off), the sentence read by
the writing-routines skill. There is no routine proposal card: a routine's run changes its own
routine itself, and a change from a run someone else's message started waits on an approval card
(a `tool.action` card in the Routines app) whose keys are Deny (`no_word`) and Allow.
Routines reads current saved settings, says where the routine stands from the
stored record ("On · next run tomorrow 9:00 am", "On · runs when a change comes in", Paused, or
its end), and offers exact routine lifecycle controls,
its Run now answering through the routines source as the Routines page does (`useRunNow`); Edit opens that routine
on the Routines page, and Delete routine waits out the pressed Undo (`pressUndoMs`) before it
goes. A routine the engine says has `ended` reads Finished or Ended (`ENDED_WORDS` in
`api/routines.ts`) where an off one reads off, and offers no Resume. Every routine change Atlas
refuses (the switch, Resume, Stop, Add, Run now) says the engine's own reason
(`RoutineRefusal`, from `api/engine-routines.ts`); only a change whose answer never came says
Atlas could not confirm it, and each Run now answer is a sentence (`runSaid`;
`tests/renderer/routine-switch.test.tsx`), except one that needs a connector first (a brief with no
calendar, `RoutineRunResult.connect`): that is a Connect card for it (`routines/ConnectToRun.tsx`),
Atlas's sentence its why. A routine's runs reach the user as Atlas cards (`docs/guides/desktop/atlas-cards.md`),
and a brief's run row says the brief's first line in words, never its Markdown
(`api/engine-routines.ts` `runWords`).

## Routine memory and monitoring

See `docs/specs/2026-10-11-routine-memory-and-monitoring.md`. All routines receive scoped memory
through scheduler admission; `UpdateRoutineProgress` is available only to the owning root proactive
execution. Transactional successful completion commits staged progress; failure/Stop retains
unfinished evidence. The pages and feeds a schedule watches are part of its trigger
(`ScheduleTrigger.watches`); their fresh comparisons run before model dispatch, with separate
observed and handled snapshots. Quiet completed checks remain in routine history and omit default
Approvals cards/notifications; failures, questions and deliverables remain visible.

## Reusing completed chat work

See `docs/specs/2026-10-11-chat-task-to-routine.md` (its recipes are gone: a routine is four
fields). Root chat has a bounded
`ReadRoutineSource` read of completed root tasks in that chat; ambiguous reads return candidates for
clarification. Recorded source choices, results and retained-file previews are historical
evidence, never inputs: what to gather fresh each run and how to present it go into the routine's
instruction (`UpdateRoutine`). Instruction edits reset memory, timing/title edits preserve it.

## Automatic routines (2026-10-13)

See `docs/adr/2026-10-13-atlas-schedules-routines-from-any-work.md`. `UpdateRoutine` with a goal saves goal-bounded future
work from chat, Compose, routines, events and narrowed subagents. RequestScope and ownership fences
still apply; model arguments cannot select an authority source. A run moves or ends its own
routine with `UpdateRoutine` update or delete; inherited deadlines constrain changes.

Origins and scope survive chat deletion. Same-dispatch recovery is separate from conservative
subject/instruction/trigger/end-date matching; reuse retains all origin links and intersects their
limits. Stop cancels same-goal derived work transitively; successful completion preserves it.
Pause fences derived work, resume skips expired slots, and stopped goals require new user direction.
Material user edits detach obsolete derivation links and reset scope; timing/title edits keep memory.

Occurrence identities persist privately at admission. A run says itself whether it is quiet
(the structured UpdateRoutineProgress outcome; an Open item's check starts quiet), from what its
instruction asks for. Reminders, requested deliverables, questions, published results/actions and
meaningful failures surface the same occurrence on Approvals. Temporary reads retry durably with bounded backoff; unchanged work and recoverable
retries send no notice. Research can precede a separately persisted card-delivery time. The
notification opens its Atlas card even when the occurrence also produced a brief document.
Routines details expose reason, origins, end constraints and Stop. Live-model and server acceptance
are tracked separately from scripted behavior evidence in the feature verification document.

The Task panel renders retained Campaign plan/progress using generated contracts; scheduled, accepted, confirmed sent/delivered and replied remain distinct there. In a chat a campaign is one line (what it may do, how many people, confirmed sends and replies, and its blockers), never counting accepted as sent. Stop remains available for displayed remaining campaign work after its chat task completes and uses task.stop; no new Skills/Projects page or renderer network boundary is introduced.

Campaign CRM activity recording uses selected native HubSpot/Salesforce/Pipedrive accounts, exact observed contact identities and durable per-account receipts. Actual sends/replies and missing people are reconciled independently of outreach; pending CRM updates appear in the Task panel (not in a chat's one campaign line). Current requested scope, ownership and Stop fences apply. See `docs/adr/2026-10-14-campaign-activity-keeps-the-selected-crm-current.md`.

## Source-change and webhook cadence

Routines displays source-change and verified-webhook cadence without inventing a scheduled time.
Custom webhook setup stays in its existing routine sheet: declared fields, transient masked/reveal
secret, rotation and non-secret test history. The server registration step is explicit; enablement
requires current signed test proof, and rotation switches the workflow off. Home/Approvals keep
card-owned questions, uploaded inputs, useful results and qualitative Grow/Save/Answer reasoning;
Open items remains the engine's private working document. See
`docs/specs/2026-10-15-atlas-event-workflows.md` and the proactive acceptance record.
