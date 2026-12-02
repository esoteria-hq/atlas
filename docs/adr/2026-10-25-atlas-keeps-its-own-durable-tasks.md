# Atlas keeps its own durable tasks, not Temporal

Status: accepted (2026-10-25).

Grok Bot runs its agents on Temporal, a durable workflow engine: every step is recorded, so a new
server picks up from the last one after a crash instead of starting over, and timers, retries and
cancellation come built in. Atlas already does each of these with its own task store in the
profile's database: leased, epoch-fenced Tasks re-claimed after a crash (`atlas/store/tasks.py`),
every tool call journalled before and after it runs, a half-done step never repeated blindly
(`atlas/api/reconciliation.py`, an interrupted send settled as unknown), checkpoints every 90
model calls, waits on the user as rows rather than held processes, and its own scheduler for
routines, `at` times, rounds and Open item checks. So Atlas does not adopt Temporal. Moving would
rewrite the harness, cards, Subagents and scheduler onto Temporal's model and add a Go server and
a Postgres database to run, for no ability Atlas lacks. On a step cut off mid-way Atlas is the
stricter of the two: Temporal runs it again, Atlas checks what happened or asks.

What Temporal did show was the gap a deploy left: the engine was cancelled mid-step, so a model
call was paid for twice and an action cut off became a question for the user. Now a stopping
engine has every run finish the step it is on, start nothing new and give its task back ready
(a restart yield, `atlas/api/engine_stop.py`, up to a minute, then cancelled as before), and a
deploy restarts every profile at once (`profiles.restart`).

## Considered options

- **Temporal, self-hosted:** free (MIT) but a second database and service to run, and the user's
  data in its step history; the rewrite above.
- **Temporal Cloud:** the same rewrite, a monthly bill on top, and the user's data leaves our
  machines.
- **Keep Atlas's tasks and close the deploy gap (chosen).**

## Consequences

Revisit this if Atlas needs what its store can't give cheaply, such as work spread over many
machines per user. Crash and restart recovery still needs its real-server check
(`docs/specs/2026-10-10-atlas-task-runtime.md`).
