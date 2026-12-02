# The engine's own work is one list, stopped in reverse

Status: accepted (2026-11-06).

Everything the engine does on its own is one list of concerns, `atlas/api/own_work.py`, in the
order they start, run by `atlas/api/engine_work.py`. Each concern is registered once, with its
name, what it does as the engine starts, when it runs and how it closes. It runs as a step of
every pass of the pass loop, as a loop of its own every so many seconds, or as a long-lived loop
of its own. Starting runs every start in order, before any loop runs, and then starts every
loop in order. Stopping ends the pass loop first, so no new work is taken up, and then closes
every concern in reverse order. A pass step or a close that breaks is logged and the rest go on.

Before this, the same work was scheduled five ways:

- loops started in `app._lifetime` and inside `task_recovery.recover_tasks`;
- a 22-step list built again on every recovery pass;
- nine tick objects slotted into that list;
- the engine's job rows;
- eleven one-shot calls at start.

Shutdown was 22 statements in a hand-picked order. Three feature flags travelled four hops to
reach the ticks they switched on. `create_app` now takes the names of the optional concerns
(`own_work=`), and `atlas serve` passes them all.

The restart yield (`2026-10-25-atlas-keeps-its-own-durable-tasks.md`) is a concern too
(`restart_yield`, whose close waits for the runs' steps). It sits in the list before the loops
that stopped with task recovery, so `stop(through="restart_yield")` stops the same pieces before
the wait as before. The collaborators the work shares with requests (sessions, the agent, the
desk, the clients, the database) are not concerns: they close after the work, in the order they
did. This amends the list of loops in `2026-10-26-background-work-keeps-going-or-says-it-stopped.md`
only in where they are started. Its supervisor still restarts each loop and reports it on
`/health`. Job rows stay rows (`2026-10-09-jobs-are-rows-not-timers.md`): the engine's jobs are
one concern, and the list says only when its worker looks.

## Considered options

- **Keep the hand-picked stop order, as an explicit second list.** It keeps shutdown exactly as
  it was, but every new concern needs a place in two lists. Among the concerns that stop between
  the restart yield and the collaborators, none uses another, so their order carries no
  behaviour.
- **One list, stop in reverse (chosen).** A new concern's place in the list sets both when it
  starts and when it stops. A boot recorded before and after showed the same starts, loops,
  `/health` order, pass steps and cadences. The pieces stopped before the wait and the
  collaborators' order are unchanged; only the independent concerns between them changed order
  (`.scratch/engine-work/issues/03-one-list.md`).
- **Every periodic concern as a job row.** This would record every run and give each one a
  stuck card. But the pass loop's steps run every half second and read the clock, so as rows
  they would claim a lease many times a second. That was left to the user for the two that kept
  their own "is it due" tables: the memory upkeep and the skill review (`.scratch/engine-work/spec.md`,
  Decisions for the user). The user agreed on 2026-11-06: both are now built-in jobs, each on a
  worker of its own one kind that an `Every` concern of its name looks for every pass, so the
  claim is one indexed query a pass, not a lease (`.scratch/upkeep-job-rows/spec.md`).

## Consequences

- A new piece of the engine's own work is one `Concern` in `own_work`'s list. If only
  `atlas serve` should run it, it also gets a name in `OwnWork`.
- Concerns are built once for each engine, so a restart of the pass loop keeps their state, as
  `ApprovalReveals` already needed.
- A tick is tested by calling it with a moment (`tests/api/test_engine_ticks.py`). The list's
  order is tested directly (`tests/api/test_own_work.py`), and the scheduler on its own
  (`tests/api/test_engine_work.py`).
