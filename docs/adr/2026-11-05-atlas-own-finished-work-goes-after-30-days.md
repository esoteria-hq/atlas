# Atlas's own finished work goes after 30 days

Status: accepted. Amends `docs/adr/2026-10-17-traces-stay-in-the-profile-and-copy-to-a-private-langfuse.md`.

Every session lasted until the user deleted it, and Atlas starts most of them itself: in the
2026-11-05 audit about 93% of runs were Wake-ups, rounds, Coordinator runs, Rolodex readings and
cards' worth research, about 5,000 sessions a profile in 12 days. Their messages, steps and Traces
made profile databases of 2 to 4.7 GB in 15 days and filled the server's disk to 97%. The user
never opens those sessions, and a Trace of work from a month ago is rarely what an Admin looks at.

So a session Atlas started itself (source `job`, `event` or `round`) goes 30 days after its work
ended, its Subagents' sessions with it: every task of the family finished, none touched since,
and nothing still shown or still owed naming it. It goes as the user's Delete takes a chat
(`task_cleanup.forget_session`): its messages and their search rows, tasks, steps, runs, Trace,
the texts no other Trace names, and the Langfuse copy, queued for deletion. 30 days is
`finished_work.KEEP_DAYS`, in code; no prompt or setting holds it. The user's chats and Compose,
and whatever their work started, keep the old rule: their Trace goes when they delete the chat.

What keeps work, however old, is a list in code (`finished_work.KEEPS_IT`), and each row keeps it
only while the user can still see or act on it: an approval card waiting, sent or failed, or
dismissed where the Trail lists it to bring back (a draft Atlas dismissed itself is listed
nowhere); an Atlas card on Home or Needs you, once shown, or still due (one never shown, such as
"Your Mac is connected" the Coordinator dropped, keeps nothing); a notice not yet delivered and
under 30 days old; a connect card, Secure Form, secret request, login card or question still
open; a document or file; the runs a routine's history lists (its newest 50,
`routines.HISTORY_RUNS`) and the one its next run reads; an open Open item it began; a campaign;
a meeting's promise filed as it; a report the Coordinator hasn't decided; a card's worth research at
work; and the user's own ask boxes. A first measure on the three production profiles kept 23 to
53% of Atlas's sessions and every Wake-up, nearly all through Atlas cards never shown and stuck
notices delivered long ago; those no longer keep anything. Every other column naming a session,
task or run is listed as going with the work or coping without it (`GOES_WITH_IT`), and a test
fails when a new one is in neither list, so a table added later can't lose its rows to the expiry
unnoticed.

What outlives an expired session is kept in rows of its own: its source by id
(`expired_sessions`), so a memory line it wrote still says it came from Atlas's own work rather
than from a deleted chat; how a Rolodex reading's task ended and when, so What Atlas did keeps its
"Read what's new into your Rolodex" rows; and a quiet routine run's ending and words by its task
(`expired_routine_runs`; `routine_runs` is written by position, so it can take no new column
without breaking the release before), so What Atlas did still lists it. A card's worth research's source material is
emptied with its session, its refs kept, as Forget everything does: "How?" names sources by their
refs, and only research at work checks its own material. The rest of what reads old work
already copes: a round's note and a reading's mark stay in their own rows, and spend stays in
`usage`. A brief's run keeps its work whole: its brief row hangs on its task, and briefs are few.

## A run's start goes after 7 days

Each run also records what it began from (`runs.start` and its texts in `run_texts`): the
settings, accounts, tools, tool catalog, session instructions and the whole visible message
history, so a whole-run Rerun can start it again. That is a second copy of messages the session
already keeps, and Grok Bot keeps none. Measured on the busiest production profile, 947 MB of its
1.6 GB of Trace texts were named only by runs' starts. So the start of a run of Atlas's own work
(the same sessions as above, a Subagent's of the user's chat excepted) goes 7 days after the run
ended (`finished_work.START_KEEP_DAYS`), and each text no other run or call names goes with it.
Its model and tool calls stay until the work expires, so one call can still be Rerun from its own
request; a whole-run Rerun of it says its start was kept 7 days.

A run that failed or was flagged keeps its start as long as its work: it ended `failed` or
`crashed`, came out failed or stuck, carries a mark a person gave (the user's thumbs or
correction, or an Admin saving it in a test set, which now marks it) or a `stalled` or `length`
mark, or a test set's Rerun used it (`finished_work.MARKS_KEEPING_THE_START`). Those are the runs
someone may Rerun whole. A `model_error`, `tool_failure` or `stopped` mark alone keeps nothing: a
run that hit a retried model timeout or one failed tool call and still ended normally is an
ordinary run. Counted on the two busiest production profiles, keeping every marked run kept 87%
and 68% of Atlas's runs and 750 of 922 MB and 807 of 895 MB of their start texts, nearly all
through `model_error` (3,989 and 3,294 runs, DeepSeek timeouts that were retried), `tool_failure`
(3,673 and 1,773) and `stopped` (690 and 468). The narrower rule keeps 18% and 1% of the runs and
43 and 8 MB, so about 95% comes back. A run with no recorded end keeps its start too. The Langfuse
copy reads the start only for the message the run answered, and is sent within seconds of the
run's end; one held up past 7 days goes without that message. The same pass drops the starts, 100
runs at a time, and hands the freed pages back.

## Giving the space back

A delete in SQLite only frees pages inside the file. Profile databases were made with
auto-vacuum off, so they would stop growing but never shrink, and turning auto-vacuum on needs the
whole database rebuilt once. A new database is now made with incremental auto-vacuum, and after
each pass that expired work the engine hands the freed pages back 4 MB at a time, each a short
write (`db.give_back_free_pages`). An existing database is rebuilt once by `atlas compact`, with
its engine and worker stopped: `VACUUM INTO` a new file with incremental auto-vacuum on, checked,
then put in its place. It refuses while anything has the database open, and without room for the
copy, which needs about the size of what the database still holds.

Expiry deletes a few sessions at a time, each in its own transactions, and a session's delete
now drops only the texts its own runs named, where it used to scan every Trace text; a first
backlog of thousands of sessions never holds the write lock for long.

## Considered options

- **Plain `VACUUM` at deploy.** Rejected: deploys migrate while the engines still run, so it would
  hold every writer for minutes, and in WAL mode it needs room for two copies of what the
  database holds, which a nearly full disk doesn't have. `VACUUM INTO` with the profile stopped
  needs one.
- **Leave auto-vacuum off and let freed pages be reused.** Kept as what happens until `atlas
  compact` runs: the file stops growing, but the disk gets nothing back.
- **Keep the session and task rows, empty their messages and steps,** as Forget everything does
  for a routine's run. Rejected for Atlas's own work: every table hanging off a session would need
  its own delete beside the Delete path, and nothing shown reads those rows once the work is done.
- **Expire Langfuse's copies on their own 90 days.** Rejected: keeping a copy's expiry needs its
  row, and the rule "a Trace goes when its session does" stays simplest kept everywhere.

## Consequences

- A Rerun of Atlas's own work is possible only within its 30 days, and a whole-run Rerun only
  within 7 unless the run failed or was flagged.
- A search of past work (`session_search`, a card's worth research reading old runs) finds Atlas's
  own work of the last 30 days, and anything a card or document still keeps.
- Work kept by a card stays whole, however large; a card the user dismissed keeps its work, as
  the Trail can still bring it back.
- A Result on the Trail from an Atlas card that was never shown goes with its work after 30 days.
- To shrink an existing profile's database, an operator runs `atlas compact` once with the profile
  stopped (`infra/server/README.md`).
