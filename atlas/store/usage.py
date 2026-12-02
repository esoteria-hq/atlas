"""Tokens and cost of each model call, by task, and every session's running totals; how much of
the input came from the prompt cache."""

import logging
import sqlite3
from dataclasses import astuple, dataclass
from typing import Literal

from atlas.store import traced_call
from atlas.store.db import transaction

logger = logging.getLogger(__name__)

# The purpose of a model call, including background reads and cloud vision.
type Task = Literal[
    "run",
    "task_checkpoint",
    "title",
    "compression_summary",
    "memory_upkeep",
    "your_voice",
    "llm_wiki",
    "rolodex",
    "vision",
    "request_scope",
    "routine_reading",
    "app_act_reading",
    "draft_revising",
    # The side model's check of what a message is about, for a routine's `about` filter.
    "routine_filter",
    # The one-off rewrite of a routine saved before the routine rework (`api.routine_rewrites`),
    # and the one-off description of a routine that has none (`api.routine_descriptions`).
    "routine_rewrite",
    "auto_review",
    # The weekly skill review's look back over the user's week (`api.skill_review`).
    "skill_review",
    # Atlas's coding agent's calls through the model relay (`api.model_relay`).
    "coding_job",
    # Reading a meeting's write-up into parts (`api.write_up_parts`).
    "write_up",
    # The weekly Lessons review's look over what became of Atlas's cards (`api.lessons_review`).
    "lessons_review",
]


@dataclass(frozen=True)
class Usage:
    """What one or more model calls used, and what that cost.

    The input splits three ways that add up to everything sent: `input_tokens` were neither
    read from nor written to the prompt cache, `cached_tokens` were read from it and
    `cache_write_tokens` were written to it. `output_tokens` counts every generated token, the
    `reasoning_tokens` among them.
    """

    input_tokens: int = 0
    cached_tokens: int = 0
    cache_write_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    cost_usd: float = 0.0

    def __add__(self, other: "Usage") -> "Usage":
        """Both calls' usage together, e.g. the total of a run's model calls."""
        return Usage(
            *(mine + theirs for mine, theirs in zip(astuple(self), astuple(other), strict=True))
        )


@dataclass(frozen=True)
class ModelCall:
    """One recorded model call: what it was for, the model, what it used and when (Unix time).

    A run call names the assistant message its reply was stored as; a side call names none.
    """

    task: Task
    model: str
    usage: Usage
    at: float
    message_id: int | None = None


@dataclass(frozen=True)
class SessionCache:
    """A session's calls in a window: everything they sent and how much was read from the cache."""

    session_id: str
    input_tokens: int
    cached_tokens: int


@dataclass(frozen=True)
class TaskCache:
    """One task's calls in a window, in every session and none."""

    task: Task
    calls: int
    input_tokens: int
    cached_tokens: int


@dataclass(frozen=True)
class CallsCache:
    """Some calls in a window: how many, everything they sent and how much was read from the
    cache."""

    calls: int
    input_tokens: int
    cached_tokens: int


@dataclass(frozen=True)
class CacheRates:
    """Sessions least cached first; tasks least cached first; a run's calls split into each
    session's first and the rest, since a first call reads from the cache only what other
    sessions of its kind sent (`harness.session_context`). `input_tokens` is everything sent."""

    sessions: list[SessionCache]
    tasks: list[TaskCache]
    first_runs: CallsCache = CallsCache(0, 0, 0)
    later_runs: CallsCache = CallsCache(0, 0, 0)


def record_usage(
    connection: sqlite3.Connection,
    session_id: str | None,
    *,
    task: Task,
    model: str,
    usage: Usage,
    now: float,
    message_id: int | None = None,
) -> None:
    """Record a finished model call's usage and add it to its session's counters, together.

    A run call passes `message_id`, the assistant message its reply was stored as; a call of no
    session (the Rolodex's AI reading) passes no session.
    """
    # The call it records is the one the code last began; its Trace learns what it was for.
    call_id = traced_call.last.get()
    with transaction(connection):
        connection.execute(
            "INSERT INTO usage (session_id, task, model, input_tokens, cached_tokens,"
            " cache_write_tokens, output_tokens, reasoning_tokens, cost_usd, created_at,"
            " message_id, call_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (session_id, task, model, *astuple(usage), now, message_id, call_id),
        )
        if call_id is not None:
            connection.execute(
                "UPDATE trace_calls SET kind = ?, message_id = ? WHERE id = ?",
                (task, message_id, call_id),
            )
            traced_call.last.set(None)
        connection.execute(
            "UPDATE sessions SET input_tokens = input_tokens + ?,"
            " cached_tokens = cached_tokens + ?, cache_write_tokens = cache_write_tokens + ?,"
            " output_tokens = output_tokens + ?, reasoning_tokens = reasoning_tokens + ?,"
            " cost_usd = cost_usd + ? WHERE id = ?",
            (*astuple(usage), session_id),
        )
    sent = usage.input_tokens + usage.cached_tokens + usage.cache_write_tokens
    logger.info(
        "model call %s (%s): %d input tokens, %d cached, %d written (%.0f%% cached)",
        task,
        f"session {session_id}" if session_id else "no session",
        sent,
        usage.cached_tokens,
        usage.cache_write_tokens,
        100 * usage.cached_tokens / sent if sent else 0,
    )


def task_cost(connection: sqlite3.Connection, task: Task, *, since: float | None = None) -> float:
    """What the task's calls have cost in all, in US dollars; with `since`, those from then on."""
    (cost,) = connection.execute(
        "SELECT coalesce(sum(cost_usd), 0) FROM usage WHERE task = ? AND created_at >= ?",
        (task, since if since is not None else float("-inf")),
    ).fetchone()
    return float(cost)


def task_cost_reached_at(
    connection: sqlite3.Connection, task: Task, dollars: float
) -> float | None:
    """When the task's calls, in the order made, first cost `dollars` in all (Unix seconds);
    None while they haven't."""
    row = connection.execute(
        "SELECT created_at FROM (SELECT created_at, sum(cost_usd) OVER (ORDER BY id) AS spent"
        " FROM usage WHERE task = ?) WHERE spent >= ? ORDER BY spent LIMIT 1",
        (task, dollars),
    ).fetchone()
    return None if row is None else float(row[0])


def session_usage(connection: sqlite3.Connection, session_id: str) -> Usage:
    """The session's counters: the sum of its recorded calls; zero for a session never stored."""
    row = connection.execute(
        "SELECT input_tokens, cached_tokens, cache_write_tokens, output_tokens, reasoning_tokens,"
        " cost_usd FROM sessions WHERE id = ?",
        (session_id,),
    ).fetchone()
    return Usage(*row) if row else Usage()


def model_calls(connection: sqlite3.Connection, session_id: str) -> list[ModelCall]:
    """The session's recorded model calls, oldest first."""
    rows = connection.execute(
        f"SELECT {_CALL_COLUMNS} FROM usage WHERE session_id = ? ORDER BY id", (session_id,)
    ).fetchall()
    return [_model_call(*row) for row in rows]


_SENT = "sum(input_tokens + cached_tokens + cache_write_tokens)"
_LEAST_CACHED = f"1.0 * sum(cached_tokens) / max(1, {_SENT})"


def cache_rates(connection: sqlite3.Connection, *, since: float) -> CacheRates:
    """How much of the input each session and each task sent from `since` (Unix seconds) on was
    read from the prompt cache."""
    sessions = connection.execute(
        f"SELECT session_id, {_SENT}, sum(cached_tokens) FROM usage"
        " WHERE created_at >= ? AND session_id IS NOT NULL"
        f" GROUP BY session_id ORDER BY {_LEAST_CACHED}, session_id",
        (since,),
    ).fetchall()
    tasks = connection.execute(
        f"SELECT task, count(*), {_SENT}, sum(cached_tokens) FROM usage WHERE created_at >= ?"
        f" GROUP BY task ORDER BY {_LEAST_CACHED}, task",
        (since,),
    ).fetchall()
    first, later = (
        CallsCache(
            *connection.execute(
                f"SELECT count(*), coalesce({_SENT}, 0), coalesce(sum(cached_tokens), 0) FROM usage"
                f" WHERE task = 'run' AND created_at >= ? AND id {kind} (SELECT min(id)"
                " FROM usage AS earliest WHERE earliest.session_id = usage.session_id"
                " AND earliest.task = 'run')",
                (since,),
            ).fetchone()
        )
        for kind in ("=", ">")
    )
    return CacheRates(
        [SessionCache(*row) for row in sessions], [TaskCache(*row) for row in tasks], first, later
    )


def calls_of(connection: sqlite3.Connection, task: Task) -> list[ModelCall]:
    """Every recorded call of `task`, whatever its session, oldest first."""
    rows = connection.execute(
        f"SELECT {_CALL_COLUMNS} FROM usage WHERE task = ? ORDER BY id", (task,)
    ).fetchall()
    return [_model_call(*row) for row in rows]


def last_model_call(
    connection: sqlite3.Connection, session_id: str, task: Task
) -> ModelCall | None:
    """The session's latest recorded call for `task`, or None when it has none."""
    row = connection.execute(
        f"SELECT {_CALL_COLUMNS} FROM usage WHERE session_id = ? AND task = ?"
        " ORDER BY id DESC LIMIT 1",
        (session_id, task),
    ).fetchone()
    return None if row is None else _model_call(*row)


_CALL_COLUMNS = (
    "task, model, input_tokens, cached_tokens, cache_write_tokens, output_tokens,"
    " reasoning_tokens, cost_usd, created_at, message_id"
)


def _model_call(
    task: Task,
    model: str,
    input_tokens: int,
    cached_tokens: int,
    cache_write_tokens: int,
    output_tokens: int,
    reasoning_tokens: int,
    cost_usd: float,
    at: float,
    message_id: int | None,
) -> ModelCall:
    usage = Usage(
        input_tokens, cached_tokens, cache_write_tokens, output_tokens, reasoning_tokens, cost_usd
    )
    return ModelCall(task, model, usage, at, message_id)
