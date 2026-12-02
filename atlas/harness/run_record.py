"""Each run's row (`store.runs`): begun as its task's execution starts, ended however it ends."""

import logging
import sqlite3
from pathlib import Path
from typing import assert_never

from atlas import paths
from atlas.harness import rerun_state
from atlas.harness.events import MessageComplete
from atlas.harness.prompt import SURFACE_OF
from atlas.store import paid_calls, run_marks, run_outcomes, runs, tasks, traces
from atlas.store.connections import list_connections
from atlas.store.sessions import find_session
from atlas.store.usage import Usage

# A Subagent's toolset (`frozen_prompt._SUBAGENTS`): its prompt has no surface section.
_SUBAGENTS = "child"
logger = logging.getLogger(__name__)


def begun(
    database: sqlite3.Connection, task: tasks.Task, *, model: str, now: float
) -> runs.Running | None:
    """Record the starting state without letting an unavailable trace store interrupt the task."""
    try:
        return _begun(database, task, model=model, now=now)
    except sqlite3.Error:
        logger.exception("Could not record the start of a run")
        return None


def _begun(
    database: sqlite3.Connection, task: tasks.Task, *, model: str, now: float
) -> runs.Running:
    session = find_session(database, task.session_id)
    surface = (
        None
        if task.toolset == _SUBAGENTS
        else (session.surface if session and session.surface else SURFACE_OF[task.trigger])
    )
    return runs.begin(
        database,
        session_id=task.session_id,
        task_id=task.id,
        trigger=task.trigger,
        toolset=task.toolset,
        surface=surface,
        prompt_version=session.prompt_version if session else None,
        model=model,
        now=now,
        start=runs.Start(
            task.message_id,
            [
                (connection.provider, connection.address, connection.state)
                for connection in list_connections(database)
            ],
            {
                path.name: text
                for path in (paths.user_file(), paths.memory_file())
                if (text := _memory_text(path)) is not None
            },
            state=rerun_state.capture(database, task),
        ),
    )


def _memory_text(path: Path) -> str | None:
    """A memory file as the run found it, bytes that aren't text shown as U+FFFD; None when it isn't
    there or can't be opened, which the run itself survives (memory's own reader refuses it)."""
    try:
        return path.read_bytes().decode(errors="replace")
    except OSError:
        return None


def ended(
    database: sqlite3.Connection,
    running: runs.Running | None,
    task_id: str,
    last: MessageComplete | None,
    *,
    superseded: bool,
    failure: BaseException | None,
    now: float,
) -> None:
    """Record how the run ended: from its last event and its task as the run left it; with no
    last event, cancelled or crashed (`failure`, its traceback logged once with the run), using
    what its recorded calls did; then the flags its Trace raised and, for a run Atlas started
    itself, its outcome for the user (`run_outcomes`)."""
    if running is None:
        return
    try:
        _ended(database, running, task_id, last, superseded=superseded, failure=failure, now=now)
        _subagent_ended(database, task_id)
    except sqlite3.Error:
        logger.exception("Could not record the end of a run")


def _subagent_ended(database: sqlite3.Connection, task_id: str) -> None:
    """One engine.log line when a Subagent's work ends, beside the line its start wrote
    (`delegation`), so a developer can follow dispatch in the log."""
    task = tasks.find(database, task_id)
    if task is None or task.parent_id is None or not tasks.terminal(task):
        return
    logger.info(
        "Subagent %s %s for parent %s ended %s",
        task.subagent_type or "executor",
        task.id,
        task.parent_id,
        task.status,
    )


def _ended(
    database: sqlite3.Connection,
    running: runs.Running,
    task_id: str,
    last: MessageComplete | None,
    *,
    superseded: bool,
    failure: BaseException | None,
    now: float,
) -> None:
    if last is None:
        crashed = isinstance(failure, Exception)
        if isinstance(failure, Exception):
            _logged(running, failure)
        ending: runs.Ending = "crashed" if crashed else "cancelled"
        detail = repr(failure) if crashed else None
        # No last event says what it used: what its recorded calls did.
        usage = _recorded_usage(database, running.id)
        runs.end(database, running.id, ending=ending, detail=detail, usage=usage, now=now)
    else:
        task = tasks.find(database, task_id)
        ending, detail = ("superseded", None) if superseded else _ending(last, task)
        runs.end(database, running.id, ending=ending, detail=detail, usage=last.usage, now=now)
    _flagged(database, running.id, now=now)


# Why a run the last process left going ended `cancelled` at the next start.
ENGINE_STOPPED = "The engine stopped before this run ended."


def settle_interrupted(database: sqlite3.Connection, *, now: float) -> None:
    """At start, before any run: each run the last process left going (killed, so nothing ended
    it) ends `cancelled`, as a run the engine stopping lets go of, at the last moment it
    recorded, with what its recorded calls used; its Trace is queued, flagged and its outcome
    kept, as `ended` does."""
    for run_id, last in runs.left_going(database):
        runs.end(
            database,
            run_id,
            ending="cancelled",
            detail=ENGINE_STOPPED,
            usage=_recorded_usage(database, run_id),
            now=last,
        )
        _flagged(database, run_id, now=now)


def _flagged(database: sqlite3.Connection, run_id: str, *, now: float) -> None:
    """The ended run's marks from its Trace (`run_marks.flag`) and its outcome for the user."""
    ended_run = runs.find(database, run_id)
    if ended_run is not None:
        run_marks.flag(database, ended_run, now=now)
    _concluded(database, run_id, now=now)


def _recorded_usage(database: sqlite3.Connection, run_id: str) -> Usage:
    """What the run's recorded model calls used, its side calls among them; a paid call that
    isn't a model's (a picture) is left out, as a run that ended well leaves it out of its line."""
    return sum(
        (
            call.usage
            for call in traces.calls(database, run_id)
            if call.kind not in paid_calls.KINDS
        ),
        Usage(),
    )


# The note a crash's exception carries once its run logged it (`logged_with_its_run`).
_LOGGED = "Logged with its run "


def _logged(running: runs.Running, failure: BaseException) -> None:
    """The crash's traceback, once, as an ERROR stamped with its run and session."""
    token = runs.current.set(running)
    try:
        logger.error("run %s crashed", running.id, exc_info=failure)
    finally:
        runs.current.reset(token)
    failure.add_note(f"{_LOGGED}{running.id}.")


def logged_with_its_run(failure: BaseException) -> bool:
    """Whether a run's crash already logged this exception's traceback (`ended`), so whoever
    catches it after needn't log it again."""
    return any(note.startswith(_LOGGED) for note in getattr(failure, "__notes__", []))


def _concluded(database: sqlite3.Connection, run_id: str, *, now: float) -> None:
    """Keep how a run Atlas started itself came out for the user, however it ended."""
    ended_run = runs.find(database, run_id)
    outcome = run_outcomes.decided(database, ended_run, now=now) if ended_run else None
    if outcome is not None:
        runs.concluded(database, run_id, *outcome)


def _ending(last: MessageComplete, task: tasks.Task | None) -> tuple[runs.Ending, str | None]:
    status = task.status if task else None
    match status:
        case "completed":
            return "answered", None
        case "waiting":
            return "waiting", task.wait_reason if task else None
        case "stopped":
            return "stopped", None
        case "failed":
            return "failed", (task.result if task else None) or last.error
        case "ready" | "running" | None:
            # The task goes on in a later run: it checkpointed, or another execution has it.
            return ("yielded", None) if last.status == "yielded" else ("superseded", None)
        case _:
            assert_never(status)
