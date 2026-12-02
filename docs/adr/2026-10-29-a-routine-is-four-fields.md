# A routine is four fields

A routine's content is its name, its instruction, its trigger and an optional end date
(`RoutineSaveParams` in `atlas/api/contracts/routines.py`). The trigger is a cron schedule in the
user's time zone (or a zone they named), a one-off time, or an app event: its source, the account,
the kinds of change and the exact item when one is chosen. A schedule may name the public pages,
feeds or Hacker News stories and topics it watches: Atlas reads them before the model and, when
none changed since the last run, the run finishes quiet with no model call; such a schedule keeps
the 15-minute research minimum unless the user asked for faster (`research_poll_seconds`). Who set
the routine up, the chat it came from, the goal it serves (so stopping a goal stops its
routines), revision, the switch, its next run and its catch-up window stay as bookkeeping beside
the four fields.

Gone: the requirements bundle (tools, actions, sources, accounts, Mac connectors, cloud computer,
site origins, research targets, news and feeds), the delivery kind (deliverable, reminder,
updates), monitoring as its own setting, the recipe (`RoutineWorkflow`) and a routine's card
delivery time (`deliver_at`). What they carried that a run needs is the instruction's to say:
what to gather fresh and how to present it, which changes deserve attention, that a reminder
always shows, when the goal is finished. Whether a run is quiet is the run's own call
(`routine_progress`, `proactive_result`); the engine no longer refuses quiet for a reminder. A
routine Atlas made keeps its goal's deadline as its end date, and its completion condition is
written into its instruction. The memory a routine keeps starts afresh when its instruction or
what its trigger watches changes; a change of timing alone keeps it.

A saved routine was a form of about fifteen boxes that Atlas filled in differently each time, and
the boxes had become boundaries: a routine that hadn't listed a research tool, a feed or an
account couldn't use it (`docs/adr/2026-10-29-routine-runs-get-chats-tools.md` removed the tool
list; this removes the rest). The user decided a routine has no tool restrictions, so every run
may use the research tools a chat may, under the same provider gates, cost admission and
task-family allowance.

One vendor rule stays, held to the instruction instead of a list. Canva's (Developer Terms §5.1,
scheduled reads the user's choice and never on by default): an app reached only when asked is
reached in a routine the user saved only when its instruction names the app
(`app_connections.may_reach`); Atlas's own follow-up never reaches it. LinkedIn's exact targets went
with the list: no LinkedIn or provider term asks for them, so a routine's run reads public LinkedIn
profiles, companies and posts as a chat does, under the same provider gates
(`docs/adr/2026-10-11-public-linkedin-routines-select-exact-api-targets.md`, amended). The cloud
computer itself still never opens LinkedIn outside a chat (`cloud_computer/linkedin.py`), which
replaces the routine's own browser fence.

Stored routines were converted by `202610291300_a_routine_is_four_fields.sql` mechanically,
without a model: the schedule, first event selector, webhook or Linear team became the trigger,
monitoring's page, feed or Hacker News source its watches, the goal's deadline the end date, and
the recipe, attention, reminder, update-check, finish, news, LinkedIn, research and source lines
were appended, whole, to a copy of the instruction (`converted_instruction`), which the routine
runs by until it is next saved (`routines.save` clears it). The migration only expands: the old
columns, the instruction and the routine proposals stay as the release before wrote them, and an
event trigger is also written to `requirements_json` in the shape that release reads, which keeps
the table's CHECK letting an event routine with no next run stay on. A later migration drops them.

## Considered options

- **Keep the requirements as hints the run reads.** Rejected: hints in a separate box drift from
  the instruction the user reads and Atlas writes, and the boxes would keep inviting fences.
- **Keep LinkedIn's exact targets, named in the instruction.** First chosen, then dropped in the
  review of 2026-10-29: the rule was Atlas's own caution when unattended LinkedIn reads were new
  (`docs/adr/2026-10-11-public-linkedin-routines-select-exact-api-targets.md`), not a term of
  LinkedIn's or ScrapeCreators', and a routine's run otherwise has chat's tools.
- **Keep `deliver_at` so research can run before its card shows.** Rejected: nothing but routines
  set it, a routine that should show at 9 runs at 9, and the card's own Not now covers the rest.
- **Rewrite stored routines with a model now.** Left to the rewrite through the
  `writing-routines` skill (`.scratch/routines-rework/issues/09-every-existing-routine-rewritten.md`); the
  mechanical conversion keeps every routine running meanwhile.
