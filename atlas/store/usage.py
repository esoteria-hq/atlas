"""Tokens and cost of each model call, by task, and every session's running totals; how much of
the input came from the prompt cache."""

import logging
import sqlite3
from dataclasses import astuple, dataclass
from typing import Literal

from atlas.store.db import transaction

logger = logging.getLogger(__name__)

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
    "routine_filter",
    "routine_rewrite",
    "auto_review",
    "skill_review",
    "coding_job",
    "write_up",
    "lessons_review",
    "ambient_decision",
    "status_line",
]


@dataclass(frozen=True)
class Usage:
    """What one or more model calls used, and what that cost.

    `input_tokens` (no cache), `cached_tokens` (read from the prompt cache) and
    `cache_write_tokens` (written to it) add up to everything sent; `output_tokens` includes the
    `reasoning_tokens`.
    """

    input_tokens: int = 0
    cached_tokens: int = 0
    cache_write_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    cost_usd: float = 0.0

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(
            *(mine + theirs for mine, theirs in zip(astuple(self), astuple(other), strict=True))
        )


@dataclass(frozen=True)
class ModelCall:
    """One recorded model call, `at` in Unix time; only a run call names its `message_id`."""

    task: Task
    model: str
    usage: Usage
    at: float
    message_id: int | None = None


@dataclass(frozen=True)
class Totals:
    """What the model calls of a scope used, summed: `cached_tokens` counts reads and writes of
    the prompt cache, `output_tokens` includes reasoning."""

    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    calls: int = 0


@dataclass(frozen=True)
class SessionCache:
    session_id: str
    input_tokens: int
    cached_tokens: int


@dataclass(frozen=True)
class TaskCache:
    task: Task
    calls: int
    input_tokens: int
    cached_tokens: int


@dataclass(frozen=True)
class CallsCache:
    calls: int
    input_tokens: int
    cached_tokens: int


@dataclass(frozen=True)
class CacheRates:
    """Sessions and tasks least cached first; a run's calls split into each session's first and
    the rest. `input_tokens` is everything sent."""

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
    call_id: str | None,
    message_id: int | None = None,
) -> None:
    """Record a finished model call's usage and add it to its session's counters, in one
    transaction, labelling its traced call `call_id` (None: nothing traced it) with what it was
    for. A run call passes `message_id`, the assistant message its reply was stored as."""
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
    (cost,) = connection.execute(
        "SELECT coalesce(sum(cost_usd), 0) FROM usage WHERE task = ? AND created_at >= ?",
        (task, since if since is not None else float("-inf")),
    ).fetchone()
    return float(cost)


def task_cost_reached_at(
    connection: sqlite3.Connection, task: Task, dollars: float
) -> float | None:
    row = connection.execute(
        "SELECT created_at FROM (SELECT created_at, sum(cost_usd) OVER (ORDER BY id) AS spent"
        " FROM usage WHERE task = ?) WHERE spent >= ? ORDER BY spent LIMIT 1",
        (task, dollars),
    ).fetchone()
    return None if row is None else float(row[0])


def session_usage(connection: sqlite3.Connection, session_id: str) -> Usage:
    row = connection.execute(
        "SELECT input_tokens, cached_tokens, cache_write_tokens, output_tokens, reasoning_tokens,"
        " cost_usd FROM sessions WHERE id = ?",
        (session_id,),
    ).fetchone()
    return Usage(*row) if row else Usage()


def usage_totals(
    connection: sqlite3.Connection, *, since: float | None = None, session_id: str | None = None
) -> Totals:
    """Every model call recorded from `since` (Unix seconds) on, or ever, of one session or of
    all, summed."""
    where = ["created_at >= ?"]
    args: list[float | str] = [since if since is not None else float("-inf")]
    if session_id is not None:
        where.append("session_id = ?")
        args.append(session_id)
    row = connection.execute(
        "SELECT coalesce(sum(input_tokens), 0),"
        " coalesce(sum(cached_tokens + cache_write_tokens), 0), coalesce(sum(output_tokens), 0),"
        f" coalesce(sum(cost_usd), 0), count(*) FROM usage WHERE {' AND '.join(where)}",
        args,
    ).fetchone()
    return Totals(int(row[0]), int(row[1]), int(row[2]), float(row[3]), int(row[4]))


def model_calls(connection: sqlite3.Connection, session_id: str) -> list[ModelCall]:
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
    rows = connection.execute(
        f"SELECT {_CALL_COLUMNS} FROM usage WHERE task = ? ORDER BY id", (task,)
    ).fetchall()
    return [_model_call(*row) for row in rows]


def last_model_call(
    connection: sqlite3.Connection, session_id: str, task: Task
) -> ModelCall | None:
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
