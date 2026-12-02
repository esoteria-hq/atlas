# To-do lists continue across a session

Status: accepted. Amends `docs/adr/2026-10-11-checklists-belong-to-tasks.md`.

Each rep message starts a new Task, and each Task began with an empty to-do list, so "now do the
other 20" lost the list. Atlas could also say it was done with items still open, because an
unfinished item never held back the answer. We copy Hermes (commit `517b5e1`, `run_agent.py`
`_hydrate_todo_store`: each new message continues the newest list): a new Task in a session starts
from the session's newest list, done items included. Lists keep their Task-owned revision,
ownership, direction and Stop fences.

Before a run gives its final answer with items still pending or in progress, it gets one reminder
to mark each item done, blocked (with a one-sentence reason) or dropped, and then answer. The
mechanism is Hermes's stop gate (`agent/turn_stop_gates.py`: the attempted answer stays as an
interim reply and is the fallback, and a reminder continues the turn): its files are published,
and it stands when the call after the reminder writes nothing. The wording is deepagents' plan
hygiene rule (commit `e6d4fbf`, `profiles/harness/_openai_codex.py`). The answer after the reminder is accepted
as it is, so the list still never decides completion. When the rep moves on to something else,
the reminder has Atlas drop the old open items with a reason, and they can be reopened later.

## Considered Options

- Carry over only the unfinished items: rejected for Hermes's simpler rule of continuing the whole
  list.
- Make the list belong to the session: rejected, because the existing fences are built around the
  Task.
- A judge model deciding whether the work is done: still deferred.
