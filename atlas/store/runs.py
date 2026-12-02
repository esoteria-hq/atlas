"""Runs: one agent run each, with its trigger, toolset, ending, model, tokens and cost, and the run
the code is in now."""

import json
import sqlite3
import uuid
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field
from typing import Any, Literal, cast

from atlas.store import trace_outbox, trace_texts
from atlas.store.db import transaction
from atlas.store.lifecycles import RUNS
from atlas.store.usage import Usage

# How a run ended. `yielded`: it checkpointed and its task goes on in a later run; `superseded`:
# another execution took its task over; `cancelled`: whoever ran it let go before it ended (the
# engine stopping, or, ended at the next start, the engine killed while it went); `crashed`: it
# raised. Declared in `lifecycles.RUNS`.
type Ending = Literal[
    "answered", "waiting", "stopped", "yielded", "failed", "superseded", "cancelled", "crashed"
]


@dataclass(frozen=True)
class Run:
    """One run as recorded. `ended_at`, `ending` and `detail` stay None while it goes on; `detail`
    is why it waits or what failed. `surface` is None for a Subagent, whose prompt has none."""

    id: str
    session_id: str
    task_id: str | None
    trigger: str
    toolset: str
    surface: str | None
    prompt_version: str | None
    model: str
    started_at: float
    ended_at: float | None
    ending: Ending | None
    detail: str | None
    # The run that assigned this one, for a Subagent's; the routine and the occurrence it did, for
    # a routine's.
    parent_run_id: str | None
    routine_id: str | None
    occurrence: str | None
    usage: Usage
    # How a proactive run ended for the user (`run_outcomes`); None for chat and Compose runs.
    outcome: str | None = None
    outcome_reason: str | None = None


@dataclass(frozen=True)
class Start:
    """What a run began from: the message it answers, the accounts its tools could reach then
    (provider, address, state), memory's words, and the nonsecret world needed to restore it."""

    message_id: int | None
    connected: list[tuple[str, str, str]]
    memory: dict[str, str]
    state: dict[str, Any] = field(default_factory=dict[str, Any])


@dataclass(frozen=True)
class Running:
    """The run the code is in: everything it does, its tools and side calls, inherits it."""

    database: sqlite3.Connection
    id: str
    session_id: str


current: ContextVar[Running | None] = ContextVar("current_run", default=None)


@dataclass(frozen=True)
class InJob:
    """The job run the code is in (`job_runs`), for the model calls a job makes outside any run."""

    database: sqlite3.Connection
    job_run_id: int
    job_id: str


job: ContextVar[InJob | None] = ContextVar("current_job_run", default=None)


def begin(
    database: sqlite3.Connection,
    *,
    session_id: str,
    task_id: str | None,
    trigger: str,
    toolset: str,
    surface: str | None,
    prompt_version: str | None,
    model: str,
    now: float,
    start: Start | None = None,
) -> Running:
    """Record a run starting now, from `start`; returns it, for `current`. A Subagent's run names
    its parent task's newest run; a routine's run names the routine and occurrence its task does.
    Memory's words are scrubbed of secrets and stored once among the Traces' texts. The task's
    earlier runs that ended waiting keep no Run outcome: their work goes on in this one, whose own
    end says how it came out (GLOSSARY: Run outcome)."""
    run_id = uuid.uuid4().hex
    with transaction(database):
        parent = database.execute(
            "SELECT runs.id FROM tasks JOIN runs ON runs.task_id = tasks.parent_id"
            " WHERE tasks.id = ? ORDER BY runs.started_at DESC, runs.rowid DESC LIMIT 1",
            (task_id,),
        ).fetchone()
        routine = database.execute(
            "SELECT routine_id, occurrence FROM routine_runs WHERE task_id = ?", (task_id,)
        ).fetchone()
        database.execute(
            "INSERT INTO runs (id, session_id, task_id, trigger, toolset, surface,"
            " prompt_version, model, started_at, parent_run_id, routine_id, occurrence)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                run_id,
                session_id,
                task_id,
                trigger,
                toolset,
                surface,
                prompt_version,
                model,
                now,
                parent[0] if parent else None,
                *(routine or (None, None)),
            ),
        )
        if start is not None:
            _record_start(database, run_id, start)
        database.execute(
            "UPDATE runs SET outcome = NULL, outcome_reason = NULL"
            " WHERE task_id = ? AND outcome = 'waiting' AND id <> ?",
            (task_id, run_id),
        )
    return Running(database, run_id, session_id)


def ran_on(model: str) -> None:
    """The run going (`current`) runs on `model`, not the one it began naming: a subscription's,
    which its runner learns once Claude Code or Codex starts the turn. Outside a run, nothing."""
    running = current.get()
    if running is None:
        return
    with transaction(running.database):
        running.database.execute("UPDATE runs SET model = ? WHERE id = ?", (model, running.id))


def start_of(database: sqlite3.Connection, run_id: str) -> Start | None:
    """What the run began from; None for a run recorded before runs kept it."""
    row = database.execute("SELECT start FROM runs WHERE id = ?", (run_id,)).fetchone()
    if row is None or row[0] is None:
        return None
    kept = json.loads(row[0])
    memory = {
        name: trace_texts.text_of(database, fingerprint)
        for name, fingerprint in kept["memory"].items()
    }
    connected = [
        (str(provider), str(address), str(state)) for provider, address, state in kept["connected"]
    ]
    saved: object = kept.get("state")
    state: dict[str, Any] = {}
    if isinstance(saved, dict):
        parts = cast(dict[str, str], saved)
        state = {
            name: json.loads(trace_texts.text_of(database, part)) for name, part in parts.items()
        }
    elif isinstance(saved, str) and saved:
        # A run recorded before each part was a text of its own: the whole state in one.
        state = json.loads(trace_texts.text_of(database, saved))
    return Start(kept["message_id"], connected, memory, state)


def _record_start(database: sqlite3.Connection, run_id: str, start: Start) -> None:
    keep = trace_texts.Keeper(database)
    named = {name: keep.text(words)[trace_texts.REF] for name, words in start.memory.items()}
    # Each part a text of its own, so a part most runs start alike with (the tool catalog, most of
    # a start) is scrubbed and kept once rather than again in every run's whole.
    state = {
        name: keep.text(json.dumps(part, ensure_ascii=False))[trace_texts.REF]
        for name, part in start.state.items()
    }
    database.executemany(
        "INSERT OR IGNORE INTO run_texts (run_id, fingerprint) VALUES (?, ?)",
        [(run_id, fingerprint) for fingerprint in keep.named],
    )
    kept = {
        "message_id": start.message_id,
        "connected": json.loads(trace_texts.scrubbed(json.dumps(start.connected))),
        "memory": named,
        "state": state,
    }
    database.execute("UPDATE runs SET start = ? WHERE id = ?", (json.dumps(kept), run_id))


def end(
    database: sqlite3.Connection,
    run_id: str,
    *,
    ending: Ending,
    detail: str | None,
    usage: Usage,
    now: float,
) -> None:
    """Record how the run ended and what its model calls used, and queue its Trace for Langfuse
    (`trace_outbox`), with credentials scrubbed from its detail. A run ends once: a second end
    changes nothing."""
    with transaction(database):
        RUNS.move(
            database,
            run_id,
            ending,
            sets={
                "ended_at": now,
                "detail": trace_texts.scrubbed(detail) if detail else detail,
                **asdict(usage),
            },
        )
        trace_outbox.queue_run(database, run_id, now=now)


def left_going(database: sqlite3.Connection) -> list[tuple[str, float]]:
    """Each run that has no ending, with the last moment it recorded: its start, or the latest a
    model call of it began or ended or a tool call of it ended."""
    rows = database.execute(
        "SELECT id, max(started_at,"
        " coalesce((SELECT max(coalesce(ended_at, started_at)) FROM trace_calls"
        " WHERE run_id = runs.id), 0),"
        " coalesce((SELECT max(ended_at) FROM trace_tool_calls WHERE run_id = runs.id), 0))"
        " FROM runs WHERE ending IS NULL ORDER BY started_at, rowid"
    ).fetchall()
    return [(str(run_id), float(last)) for run_id, last in rows]


_COLUMNS = (
    "id, session_id, task_id, trigger, toolset, surface, prompt_version, model, started_at,"
    " ended_at, ending, detail, parent_run_id, routine_id, occurrence, input_tokens,"
    " cached_tokens, cache_write_tokens, output_tokens, reasoning_tokens, cost_usd, outcome,"
    " outcome_reason"
)


def recent(
    database: sqlite3.Connection,
    *,
    limit: int = 50,
    trigger: str | None = None,
    toolset: str | None = None,
    since: float | None = None,
    until: float | None = None,
) -> list[Run]:
    """The profile's newest runs, newest first; with `trigger` or `toolset`, only those; with
    `since`, those started from then on, and with `until`, before then (`run_marks.failing` has
    the failing ones, `run_search` more ways to find runs)."""
    clauses: list[str] = []
    args: list[object] = []
    if trigger:
        clauses.append("trigger = ?")
        args.append(trigger)
    if toolset:
        clauses.append("toolset = ?")
        args.append(toolset)
    if since is not None:
        clauses.append("started_at >= ?")
        args.append(since)
    if until is not None:
        clauses.append("started_at < ?")
        args.append(until)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM runs {where} ORDER BY started_at DESC, rowid DESC LIMIT ?",
        (*args, limit),
    )
    return [_run(row) for row in rows]


def find(database: sqlite3.Connection, run_id: str) -> Run | None:
    row = database.execute(f"SELECT {_COLUMNS} FROM runs WHERE id = ?", (run_id,)).fetchone()
    return _run(row) if row else None


def of_task(database: sqlite3.Connection, task_id: str) -> list[Run]:
    """The task's runs, oldest first."""
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM runs WHERE task_id = ? ORDER BY started_at, rowid", (task_id,)
    )
    return [_run(row) for row in rows]


def concluded(database: sqlite3.Connection, run_id: str, outcome: str, reason: str) -> None:
    """Keep how the ended run came out for the user (`run_outcomes.decided`)."""
    with transaction(database):
        database.execute(
            "UPDATE runs SET outcome = ?, outcome_reason = ? WHERE id = ?",
            (outcome, trace_texts.scrubbed(reason)[:500], run_id),
        )


def _run(row: tuple[Any, ...]) -> Run:
    return Run(*row[:15], usage=Usage(*row[15:21]), outcome=row[21], outcome_reason=row[22])
