# Brief skills and delivery

Superseded where it names Projects by [One home folder on the cloud computer](../adr/2026-10-31-one-home-folder-on-the-cloud-computer.md): Projects are dropped, and every task shares one home folder.

Atlas ships three complete workflows: `morning-brief`, `meeting-brief` and `meeting-write-up`.
A routine supplies when and for whom; the effective skill supplies how to research and write.

## Defaults and personal workflows

Bundled packages live under `skills/`. A personal package under the user's profile skills with
exactly the same logical name replaces the entire bundled package, including description,
procedure, structure and `sources` frontmatter. There is one effective candidate in the model
index; Skills management can still inspect both source-qualified packages. Project precedence
and same-tier ambiguity remain unchanged. Disabled or invalid personal packages fail explicitly
rather than silently running the bundled default.

Customization reads the existing package, preserves its supporting files and saves a complete
personal copy. Subsequent edits require its inspected version. `skill_reset` removes the inspected
personal version to restore the bundled default. No other user or bundled package is changed.
Scheduling changes belong to routine/settings configuration. One-off requests are not persisted
as preferences unless the user asks; a lasting change ("from now on, start my meeting briefs with
why we're meeting"), said in chat or a reply on the brief's card, is that ask, saved straight
away as the user's own version of the brief's skill, with only that change made, and confirmed in
one line (`docs/adr/2026-11-04-a-lasting-change-is-the-users-own-skill.md`, which retired Brief notes). The version loads wherever the skill does, a
write-up in chat included, and keeps the default's `sources` unless the change is to them. Which meetings get a pre-meeting brief or a write-up is a
switch (every meeting, or only those with someone outside the user's company), checked before
the run is admitted, so a meeting it leaves out starts no run. Notes and switches are listed on
What Atlas knows with Edit, Forget and Undo. A personal package is for the rare ask to write the
whole brief the user's own way. Atlas uses Hermes as a pattern reference; these packages
and implementation are original, rather than copied Hermes code.

Each execution loads the current logical skill and snapshots its full package version. Required
`sources` frontmatter is an explicit list of calendar, email, slack, crm, wiki, web and transcript.
The runtime narrows concrete tools and their discovery bridge, so excluded tools cannot run.
Connectors are optional: disconnected sources produce disclosed coverage gaps. The invite and
ready transcript are event inputs; the allowlist governs additional source queries. Existing
profile memory is retained. Prior documents are bounded evidence and only reused when produced
with the same effective skill version, preventing a changed workflow from inheriting old text.
Skills customize research and prose; automatic briefs offer reading tools and task progress,
not arbitrary sends, edits or custom executable helpers.

## Automatic lifecycle

The engine creates three persisted built-in routines, enabled by default, independently of a
connected desktop. Morning runs at 06:00 in the user's saved timezone, configurable as HH:mm in
Settings > Alerts. The saved HH:mm remains a quoted string in config.yaml, including 00:00 and
23:59, so Settings and delivery read the same local time. Without a saved timezone, morning
execution waits. A restart catches up only within two hours of today's slot; there is no historical
backlog. The local date deduplicates automatic morning occurrences. Explicit requests can always create another edition.

The selected connected primary calendar is checked every 30 seconds while pre-meeting briefs
are enabled, over a bounded two-day window. Accepted timed meetings get one brief: the day before
a first meeting with someone from outside the user's company (`brief_delivery.FIRST_AHEAD`), time
to prepare for a new prospect, and an hour before any other (`brief_delivery.AHEAD`); a late
invitation gets it at once, and a meeting already briefed at the user's request gets no other. A
meeting that met before under its title with its people (a repeating one) is, when its brief is
due on its schedule, handed the brief the user was last given of it (`last_time`, never one the
Coordinator dropped), and its skill leads with what changed since, or says in one line that
nothing did and sets the brief quiet; a brief the user asks for is always whole. One the
Coordinator drops, or set quiet, is no document; one it hasn't decided on yet is listed
(2026-11-11, replacing a first edition a day ahead and a refresh 30 minutes before, which made two
briefs of every daily meeting). Briefs notify no one, so the hours the user lets Atlas write first
don't move them; only a brief's stuck card notifies, and waits for those hours.
Declined/all-day/started meetings are ineligible. Tentative and
unanswered invites are prepared only when the user asks; an event the user organizes counts as
accepted. Cancelled, moved or
newly declined meetings and changed calendar selections hide stale preparation and stop its
unfinished tasks after a successful complete poll; failed or truncated calendar reads do not
infer cancellations. Moving back to an old time creates a new revision. Queued preparation
cannot start after the meeting starts. Provider truncation is disclosed; missing events beyond
a provider's listing limit cannot be automatically prepared until returned by that provider.

Ready transcripts are atomically recorded in a durable outbox with their exact immutable
payload. Record identity plus payload hash deduplicates repeated completion, including after
restart. A changed transcript (a retried transcription) produces a new write-up; a corrected
speaker name doesn't: the user asks for the rewrite (`write_up.rewrite`, which keeps the earlier
write-up for `write_up.undo_rewrite`). Disabling post briefs
consumes pending events without generating a backlog. Off-calendar recordings are supported.
Long transcripts supply a bounded opening excerpt and a task-specific `brief_transcript` pager;
the skill reads all relevant turns before finishing and discloses capture gaps.

A meeting Atlas didn't record is written up from the user's Meeting-notes app (Granola: a hosted
preset whose catalog row names its `meeting_notes` listing tools, `search_meetings` with the days
to list, else `list_meetings`), which can't tell Atlas when its notes are ready. Brief delivery
looks instead, while post briefs are on and such an app is connected. Its candidates come from
the calendar read it already makes, never a read of its own: the pre-meeting briefs' read, every
30 seconds, also covers the last two hours, and with those briefs off the calendar is read every
five minutes for this alone. A candidate ended within the last two hours (Granola writes its
notes within minutes; later, a write-up is no longer the day's), with someone from outside the
user's company, kept by the user's switch (`brief_notes.leaves_out`), with no Atlas recording and
no write-up from notes yet. The app is asked at 1, 3, 5, 10, 15, 30, 60, 90 and 115 minutes after
the meeting ended, one call serving every meeting due then, a failed call counting as a look.
Its answer is read into one entry per meeting (Granola's `<meeting title date>` elements with
their `<known_participants>`, or JSON objects with a title and a time); text that is neither holds
none. A meeting has notes there when exactly one entry carries its whole title at its time (from
half an hour before it starts to its end, a time with no zone read in the user's; a day alone,
the meeting's day) and, when both name guests besides the user, shares one; and that entry fits
no other calendar meeting of the same title. One that fits more is logged and written up from
notes only when the user asks. A meeting with notes is admitted once (occurrence
`notes:<meeting>`) to the same write-up run as a recording's, its instruction (never its source
material) naming the app; the run reads the notes and transcript there itself, drafts the
follow-up and says which record it was written from. Notes not there yet mean no write-up until a
later look finds them; after the two hours, none. A recording that comes after brings no second
write-up: the user can have it rewritten from the recording. Such a write-up keeps no transcript,
so it is not read into parts: its page shows the write-up itself, and its promises reach no
promise tracking (`meeting_promises`) until a rewrite from a recording. Gong has no listing tool
named yet, so only chat writes up from it.

A finished write-up is read into parts by one strict-JSON model call over its Markdown and
transcript, the transcript outranking the write-up: summary, decisions, risks (each raised in
the meeting, with its quote, or Atlas's own reading) and promises (the user's, theirs or unclear,
each with its quote, any condition or hedge, due, whether Atlas or the user does it and what only
the user can supply first). A decision or promise whose quote isn't in the transcript is taken
out and listed as unbacked; a risk said to be raised whose quote isn't there is kept as Atlas's
reading. A transcript too long to send whole is said to be cut short. The parts are kept with the
write-up and its meeting and returned on `meeting.get`; promises with someone the Rolodex knows
on the meeting become their commitments. A reading that fails is kept as failed, once.

Each occurrence starts an independent durable Task; a waiting brief cannot block another
meeting. Queue saturation defers admission. Invalid workflow/skill failures
are retained once per occurrence and visible in routine history, with no successful document.
After fixing the workflow the user can explicitly refresh. Disabling a built-in stops pending
automatic work; explicit on-demand requests are still permitted. Nothing goes silent
(`.scratch/card-system/spec.md`, decision 1): a morning slot Atlas waited for whose two-hour
window passed with no brief (the queue stayed full, or the engine wasn't running) is admitted as
a Stuck card saying why, and an edition Atlas started and couldn't finish becomes one; each waits
(`try_again`) for the user's Try again, which runs that same edition, from its card or the
meeting's Brief or Write-up tab (`brief.generate` for the meeting, `write_up.rewrite`), which show
it as failed. A stuck pre-meeting brief whose meeting began stops. With pre-meeting briefs on, a
calendar Atlas lost access to is its connection's Stuck card, and no calendar left after one was
connected is one Stuck card ("Meeting briefs need your calendar") until a calendar is back.

## Delivery and requests

Completed Markdown is retained once, recovered from Task results after interruption. Home
shows recent unread briefs, Documents shows up to the newest 200 completed editions, Calendar
and meeting pages show preparation/write-up states and documents, and meeting chat receives
bounded retained context. Older documents remain addressable by ID. No automatic document
expiry is introduced. Read stamps update the list and Home. Desktop lists poll every five
seconds; Calendar keeps its existing refresh. A finished edition notifies no one (it is in
Documents and on Home); a stuck one notifies once and opens its owning card on Approvals. Ordinary document-page
answers retain their page destination. Documents remain available from Home and Documents.
A brief's result card carries its Grow, Save or Answer with the reason its run wrote
(`brief_category`, which the run's instructions ask every brief for, whatever its skill), and a meeting
brief carries no dollar figure. Meeting, morning and postmeeting surfaces preserve their
financial category independently from their no-money presentation.

Authenticated RPCs: `brief.generate`, `brief.settings`, `brief.configure`, `document.list`,
`document.get`, `document.read`. All use Pydantic wire contracts and generated desktop types.
Chat uses `brief_generate`/`brief_read` through the same admission and retention path. Pre-meeting
requests verify the current invite on the selected connected calendar first. Post requests wait
for a ready transcript; one for a meeting Atlas didn't record is refused (`NotRecorded`), and chat
is told to write it up there from the user's own record of it, Granola or Gong notes first for a
meeting with outside attendees (`meeting-write-up`, Records Atlas didn't make). Chat receives a finished body when ready within 60 seconds, otherwise a
durable task/document destination. A chat first takes the brief that already stands (written, on
its way, or waiting on the user); asked for a fresh one, it joins the brief Atlas is still writing.
Stopping the chat while it awaits generation stops only a run it started itself; a brief it took
or joined goes on.

A brief is on its way while it has no words yet and its run is going, waits on Atlas's own work
(a wait `WAIT_MEANINGS` reads as working), or is held because the model can't be called, which it
goes on from by itself once the model works (`model_holds`; `briefs.on_its_way`). One stuck,
paused or waiting on the user isn't, and neither is one whose run ended with its words while a
draft's card waits. Asking for a brief on its way joins it: `brief.generate` hands it back, and
Run now answers `running` (for the morning brief, a meeting's pre-meeting brief and its write-up
alike). Once it is written, stuck or waiting on the user, Run now and `brief.generate` write a
fresh one. The meeting page reads `drafting` for a brief on its way or waiting on the user's yes
or answer (its card asks them; `briefs.state`), and `failed` for one that failed, is stuck or is
paused.

Built-in switches also appear under Routines. Run now on the morning brief writes today's, or
answers `running` while today's is on its way (shown as "Morning brief is already running.").
Run now on the pre-meeting brief prepares the next
meeting with outside guests in the next 7 days (read live from the selected calendar); on the
write-up it writes the latest recorded meeting up again (the earlier write-up kept for Undo). With
no such meeting, `routine.run` answers `nothing` with a sentence, which stands where Run it now was
(`atlas/api/brief_run_now.py`); with no calendar connected it also names the calendar's connector
(`connect`), and the answer is a Connect card.
The accepted built-in schedule cannot be replaced by a generic routine definition; customize
its personal skill or supported brief settings instead.
Disabling automatic briefs pauses their same-goal follow-ups through the shared routine controls;
resumption retains bounded timing and skips missed slots. Explicitly requested editions and
rewrites retain independent future work. Restoring/enabling a deleted built-in admits new editions
without reviving its explicitly stopped follow-up goals.

## Verification

Agreed public seams: skill discovery/loading/saving, authenticated engine RPC and rendered desktop
flows. Scripted model/provider boundaries cover full replacement, forbidden-source rejection,
reset, timezone scheduling, both meeting editions, cancellation/rescheduling, waiting first
editions, transcript readiness/deduplication, long-transcript retrieval, failures, chat, retained
reads and notification destinations. Desktop checks cover Home, morning time and meeting readers.
