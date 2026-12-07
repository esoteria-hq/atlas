"""A run's traced model calls and its marks, as the trace, marks, crash and correction tests make
and read them."""

from contextlib import closing

from atlas.store import run_marks, runs, traces
from atlas.store.db import connect
from atlas.store.usage import Usage


def call_of(running: runs.Running, *, runs_own: bool, now: float) -> traces.Begun | None:
    """A model call begun under `running`, as a transport begins one, still going."""
    token = runs.current.set(running)
    try:
        body: dict[str, object] = {"model": "gpt-6-luna", "input": []}
        return traces.begin(running.database, body, model="gpt-6-luna", now=now, runs_own=runs_own)
    finally:
        runs.current.reset(token)


def marks_as_it_ends(running: runs.Running, ending: runs.Ending, *, now: float) -> dict[str, float]:
    """The marks `running` is flagged with as it ends with `ending`."""
    runs.end(running.database, running.id, ending=ending, detail=None, usage=Usage(), now=now)
    run = runs.find(running.database, running.id)
    assert run is not None
    run_marks.flag(running.database, run, now=now)
    return run_marks.marks_of(running.database, run.id)


def marks_of_the_run() -> dict[str, float]:
    """The marks of the profile's one run."""
    with closing(connect()) as database:
        [run] = runs.recent(database)
        return run_marks.marks_of(database, run.id)
