# Brief workflows

Briefs: brief skills, morning, pre-meeting and transcript-ready write-ups, meetings and recordings, write-up rewrites, verdicts and CRM parts, meeting promises, missed runs and delivery. Moved from `atlas/AGENTS.md`. A code path in it that doesn't start at the repo root (`store/vault.py`, `api/rounds.py`) is under `atlas/`.

See `docs/specs/2026-10-12-brief-skills-and-delivery.md`: effective personal skills replace bundled
brief packages completely, with enforced source queries. Built-in routine occurrences produce
morning, pre-meeting and transcript-ready write-ups through independent durable Tasks: one
pre-meeting brief a meeting, at the user's lead (`brief_delivery.AHEAD`, by `config.brief_pre_lead`:
15, 30 or 60 minutes before, or, the default, the day before a first meeting with someone from
outside the user's company (`FIRST_AHEAD`) and an hour before any other); a calendar removed
and the same account connected again keeps its meetings and their briefs (a meeting names its
account, `meetings.save_meeting`), and no brief goes stale while no calendar is connected; one due on its
schedule is handed the brief the user was last given of a meeting with its title and people that
met before (`briefs.last_given`), and only then may its run set it quiet; it is kept out of
Documents once the Coordinator drops it, and listed while it hasn't decided
(`written_documents._kept_back`); a recording that names no meeting is filed under the accepted
meeting on the selected calendar, read as it registers (`calendar.during`), that holds more than
half of it (`meetings._made_in`), so its write-up carries that meeting's name, and the user's
Rename takes it off that meeting into one of its own, its write-ups with it
(`meetings._taken_off`); and a
write-up of a meeting with someone from outside that Atlas didn't record once the user's
Meeting-notes app has its notes (`brief_delivery._Notes`: Granola, a preset with `meeting_notes`;
candidates from brief delivery's one calendar read (`_Meetings`, widened to `NOTES_WINDOW` back),
the app asked at `NOTES_LOOKS` after each ended, its answer matched by `api.meeting_notes.find`:
whole title, its time, guests, `unsure` logged and skipped; occurrence `notes:<meeting>`, its
instruction naming the app, no transcript kept, never read into parts, and a recording that comes
after brings no second write-up); a recording
with no speech gets a one-line write-up saying so, a Task stored completed that no model runs and
the reader below never reads (`brief_execution._unspoken`), and `meeting.get` and the calendar
say nobody spoke (`recording.skipped` and `meeting.unwritten` `no_speech`, from
`store.meetings.no_speech`: a ready transcript with not one turn with words). A stray recording
(`store.meetings.stray`: one of those that no calendar meeting holds) gets no write-up at all, and
the write-up's Run now passes over it. Completed Markdown is retained for document readers, meeting context
and notification destinations. Each finished write-up is then read into parts
(`atlas.api.write_up_parts.WriteUpReader`, woken by brief delivery: one strict-JSON side call at the
`rolodex` effort, recorded as task `rolodex`), written to the user ("you") with a figure the
machine transcript garbled given as heard and called unclear: summary,
decisions, risks and the meeting's promises, each decision and promise kept only when its quote is
in the transcript (the rest listed as unbacked), each risk `said` (with its quote) only when its
quote is there and otherwise Atlas's own reading (`inferred`), each promise the user's
(`whose: "user"`), theirs or unclear with its `condition` or hedge as said, and the moments
worth finding (each backed by its quote), stored in
`write_up_parts` and `meeting_promises`
(`store.write_ups`) and carried by `meeting.get`'s `recording.write_up`. Code puts nothing on a
Rolodex page: the Rolodex's reading files the meeting's promises into the people's `owes` from the
transcript. A failed reading
is kept as failed and read again a little later (1 minute, then 5, 30 and 120; after the
fifth failure, never), the page showing the write-up's Markdown meanwhile; a no-speech write-up
is kept failed with no retry. Acting on it
(`api/write_up_handlers.py`, `api/contracts/write_ups.py`): `write_up.tell {recording_id, index,
answer}` files one of the user's promises as a chat task of its own (its message only the
promise picked and the user's answer to what Atlas needed, `write_up_handlers.asked`, which the
Write-up tab's `askedOf` matches; what Atlas read of it from the meeting follows for the model
alone, labelled as Atlas's guess;
`meeting_promises.task_id`, shown as the promise's `filed`), the same task again while it runs, or
`busy` when unfinished tasks reach `execution.queued_tasks` (brief admission's limit; work
waiting on the user, or held behind such work, never counts, `tasks.queued_count`);
`write_up.rate {verdict up|down|null, note?}` keeps the verdict in `write_up_verdicts`, and every
later write-up's instructions carry the five newest verdicts with their notes, and whether to
bring the Deal update (`brief_execution.crm_mode`: on until the user's `UpdateBriefNotes` set_crm
switch turns it off, nothing more on a rewrite, and then the run is given no EditCrmRecord and
`tools/write_up_crm` refuses its CRM change actions; while on, `_deals_told` tells the run the
open deals with a CRM link at the outside attendees' companies, counted, so with more than one it
updates one only when the call names it, and who already waits on a card to be added, which the
fence refuses again; the steps are `skills/meeting-write-up`'s
Updating the deal, each change through the action decision,
`docs/adr/2026-11-09-a-write-up-updates-the-deal-in-the-crm.md`);
`write_up.rewrite` admits a new `post` edition that `replaces` the newest (refused while one is
being written), and `write_up.undo_rewrite` marks it stale (stopping it if still going) so the
earlier one is the meeting's again; a rewrite that ends without words is set aside by
`briefs.publish`. A corrected speaker name no longer starts a write-up: the user asks for the
rewrite.
Markdown is retained for document readers, meeting context and notification destinations.
A finished edition notifies no one. A morning slot whose window passed with no brief
(`briefs.missed`, the slot awaited in `brief_slots`) is admitted stuck (`admit(stuck=)`), and an
edition that failed after admission (`briefs.stick_failed`; one refused at admission is
`briefs.refused` and keeps its failure) waits `try-again` with its reason, notifying once as
stuck; Try
again is `task.continue`, or `brief.generate`/`write_up.rewrite` for the meeting, which continue
that same stuck edition. `meeting.get` reads such an edition as `failed`. One rule says a brief is
on its way (`briefs.on_its_way`): no words yet, and its run going, waiting on Atlas's own work
(`waits.ENDS_BY_ITSELF`: its own work, or a limit that passes, the model held among them);
one stuck, paused or waiting on the user isn't, nor one written while a draft's card waits.
`briefs.state` reads `meeting.get`'s `drafting` from it and from a wait on the user's yes or
answer, and `failed` from a run failed, stuck or paused; `write_ups.failed` reads that,
`write_ups.writing` and `briefs.newest_pre` read `on_its_way`. A request for a brief on its way
joins it (`brief_request.going`): `brief.generate` hands it back, Run now answers `running`, and a
chat's fresh brief takes it (not the chat's to stop), so no second edition starts beside it,
whatever started the first; once it is written or stuck, a fresh one is written. A chat names a
meeting to `GenerateBrief` or `ReadBrief` by Atlas's meeting id or by the event_id
`ListCalendarEvents` gives (`brief_request.meeting_of`: a meeting kept on any connected calendar
account, the selected one first, by `meetings.of_event`, else read live on the selected account's
primary calendar and kept); an id of neither is refused leading with what didn't happen ("No brief
was made, and none is saved"), naming the account briefs follow, telling the model to tell the user
and where its event ids come from. A calendar that can't be read is refused with what it said, and a
cancelled meeting as cancelled (`MeetingCancelled`), never as an id of no meeting. Only a
pre-meeting brief must be on the selected account (`_verified`). A pre-meeting brief a
full queue keeps out is tried again each pass; still kept out within `brief_delivery.LAST_CALL`
(five minutes) of its meeting, it is admitted stuck saying so. A meeting keeps one brief card
on Home (`briefs.off_home`, read by `execution.list`): a pre-meeting brief's card leaves once a
newer edition is written or the meeting changes or ends, a write-up's a day after it was made;
and an approaching meeting that has its brief wakes no run of its own (`briefs.prepared`, in
`google_calendar_wakes` and `graph_calendar_wakes`). Brief delivery also keeps the
calendar's Stuck card (`brief_delivery.calendar_stuck`); a part of its pass that breaks (the
morning, the calendar, an edition) is logged and skipped alone, never the rest. The recovery loop
survives one bad item too: a step of its upkeep that breaks is logged and the rest run, and a
task it can't start or prepare fails, its card stuck. A routine's scheduled run that never
happened, its catch-up window passed or the queue full, is one result card for that routine
saying which run and why (`store/missed_runs.py`; a later one replaces it, and it never
notifies); a run skipped because the last is still going or stuck leaves nothing.
