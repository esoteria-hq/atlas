"""What waits to reach the user's Langfuse: finished runs' Traces, job runs' model calls, side
calls made outside any run or job (a coding job's together, every other one alone), card presses
kept in a run's Trace after the run was copied, traces to delete there and copies past their 90
days, oldest first, each failure waiting longer (twice as long, up to an hour), and what Langfuse
refused as malformed, set aside until someone retries or discards it (`atlas trace outbox`);
and the copies sent, by when, and which of them may be missing what was sent (a send whose
answer was lost).

Langfuse files a span sent twice as two, so no span is sent twice: an export whose answer was
lost counts as sent. The copy alone queues side calls and card presses, from what the profile's
Traces hold and have not yet copied (`copied_at`), so a release that drops items it doesn't know
loses none of them."""

import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from atlas.store import trace_texts
from atlas.store.db import transaction

_FIRST_WAIT = 30.0
_LONGEST_WAIT = 3600.0
# How long Langfuse keeps a copy; the Trace in the profile lasts as long as its session
# (docs/adr/2026-10-17-traces-stay-in-the-profile-and-copy-to-a-private-langfuse.md).
KEPT_THERE = 90 * 24 * 3600.0
# How many traces one deletion names: Langfuse takes up to 1000 at once.
_EACH_DELETION = 1000


@dataclass(frozen=True)
class Waiting:
    """One thing to send: a run's Trace, a job run's calls, a coding job's calls, a side call, or
    Langfuse trace ids to delete."""

    id: int
    what: Literal["run", "job", "delete", "expire", "score", "coding_job", "side", "tool"]
    run_id: str | None
    job_run_id: int | None
    trace_ids: list[str]
    attempts: int
    # A score's: the name of the run's mark it sends.
    mark: str | None = None
    # A 'coding_job' item's coding job; a 'side' item's model call, or a 'tool' item's card press
    # in its run (`queue_card_presses`).
    coding_job_id: str | None = None
    call_id: str | None = None


def queue_run(database: sqlite3.Connection, run_id: str, *, now: float) -> None:
    """Queue a finished run's Trace, once."""
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO trace_outbox (what, run_id, queued_at, next_at)"
            " VALUES ('run', ?, ?, ?)",
            (run_id, now, now),
        )


def queue_job(database: sqlite3.Connection, job_run_id: int, *, now: float) -> None:
    """Queue a job run's model calls, once, when it made any."""
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO trace_outbox (what, job_run_id, queued_at, next_at)"
            " SELECT 'job', ?, ?, ? WHERE EXISTS"
            " (SELECT 1 FROM trace_calls WHERE job_run_id = ?)",
            (job_run_id, now, now, job_run_id),
        )


def queue_jobs_left(
    database: sqlite3.Connection, trace_id_of: Callable[[int], str], *, now: float
) -> int:
    """Queue every ended job run whose model calls were never queued: its worker was killed
    during it (out of memory, the machine stopped), so it never reached its own `queue_job`.
    `trace_id_of` names a job run's trace in Langfuse; one copied or waiting already is left.
    Returns how many."""
    with transaction(database):
        left = [
            job_run_id
            for (job_run_id,) in database.execute(
                "SELECT id FROM job_runs WHERE status != 'running'"
                " AND EXISTS (SELECT 1 FROM trace_calls WHERE job_run_id = job_runs.id)"
                " AND NOT EXISTS (SELECT 1 FROM trace_outbox"
                " WHERE what = 'job' AND job_run_id = job_runs.id) ORDER BY id"
            )
            if database.execute(
                "SELECT 1 FROM trace_copies WHERE trace_id = ?", (trace_id_of(job_run_id),)
            ).fetchone()
            is None
        ]
        for job_run_id in left:
            queue_job(database, job_run_id, now=now)
    return len(left)


# How an export went: Langfuse took it; may have taken it (the request went out and its answer was
# lost), which counts as taken since Langfuse files a span sent twice as two; refused it as
# malformed; or certainly didn't take it.
type Outcome = Literal["taken", "maybe_taken", "refused", "not_taken"]

# Side calls the outbox reads: made outside any run or job, never yet copied. These three terms
# match the partial index `trace_calls_side_uncopied`, which leads with them.
_SIDE = "run_id IS NULL AND job_run_id IS NULL AND copied_at IS NULL"
# A call is settled once it is no longer going (one the engine was killed during is settled `cut`
# at its next start). One answered moments ago waits up to this many seconds for its caller to
# record its kind, which names it.
_KIND_WAIT = 60.0
_SETTLED = "status != 'going' AND (kind IS NOT NULL OR status != 'answered' OR ended_at < ?)"


def queue_side_calls(database: sqlite3.Connection, *, now: float) -> int:
    """Queue the oldest side calls settled and never copied: a coding job's calls as one item per
    coding job, every other one alone. One whose item waits already, or was refused, is passed
    over, so what Langfuse refused never hides a newer call. Never raises into a call: the worker
    queues them, not the relay or the API. Returns how many items it queued."""
    with transaction(database):
        found = database.execute(
            f"SELECT coding_job_id, id FROM trace_calls WHERE {_SIDE} AND {_SETTLED}"
            " AND NOT EXISTS (SELECT 1 FROM trace_outbox WHERE what = 'side'"
            " AND trace_outbox.call_id = trace_calls.id)"
            " AND NOT EXISTS (SELECT 1 FROM trace_outbox WHERE what = 'coding_job'"
            " AND trace_outbox.coding_job_id = trace_calls.coding_job_id)"
            " ORDER BY started_at LIMIT ?",
            (now - _KIND_WAIT, _EACH_DELETION),
        ).fetchall()
        queued = 0
        for coding_job_id, call_id in found:
            alone = coding_job_id is None
            queued += database.execute(
                "INSERT OR IGNORE INTO trace_outbox (what, coding_job_id, call_id, queued_at,"
                " next_at) VALUES (?, ?, ?, ?, ?)",
                (
                    "side" if alone else "coding_job",
                    coding_job_id,
                    call_id if alone else None,
                    now,
                    now,
                ),
            ).rowcount
    return queued


def side_calls_waiting(database: sqlite3.Connection, waiting: Waiting, *, now: float) -> list[str]:
    """The ids of the settled calls a 'coding_job' or 'side' item has never copied, in the order
    they began: what its next export carries, and nothing Langfuse took before. A call answered
    moments ago waits for its kind, as `queue_side_calls` has it wait."""
    by, value = (
        ("coding_job_id", waiting.coding_job_id)
        if waiting.what == "coding_job"
        else ("id", waiting.call_id)
    )
    return [
        call_id
        for (call_id,) in database.execute(
            f"SELECT id FROM trace_calls WHERE {by} = ? AND {_SIDE} AND {_SETTLED}"
            " ORDER BY started_at, rowid",
            (value, now - _KIND_WAIT),
        )
    ]


def coding_job_copied(database: sqlite3.Connection, coding_job_id: str) -> bool:
    """Whether Langfuse took any of the coding job's calls (or may have), and so its trace's root
    span."""
    return (
        database.execute(
            "SELECT 1 FROM trace_calls WHERE coding_job_id = ? AND copied_at > 0 LIMIT 1",
            (coding_job_id,),
        ).fetchone()
        is not None
    )


def after_side_export(
    database: sqlite3.Connection,
    waiting: Waiting,
    call_ids: list[str],
    trace_id: str,
    *,
    at: float,
    now: float,
    outcome: Outcome,
) -> None:
    """Fence a side export, as `after_job_export` does a job's, by the exact calls exported: the
    trace is noted sent (whatever the outcome, so its expiry and Forget everything reach it), and
    the calls copied once Langfuse took them or may have, so a later export never sends them
    again. Calls a refused 'coding_job' item carried are noted on it for its discard. A
    call gone meanwhile (its chat deleted, Forget everything) deletes the trace."""
    with transaction(database):
        if call_ids and all(
            database.execute("SELECT 1 FROM trace_calls WHERE id = ?", (call_id,)).fetchone()
            for call_id in call_ids
        ):
            copied(
                database, trace_id, at=at, uncertain_at=now if outcome == "maybe_taken" else None
            )
            if outcome in ("taken", "maybe_taken"):
                database.executemany(
                    "UPDATE trace_calls SET copied_at = ? WHERE id = ?",
                    [(now, call_id) for call_id in call_ids],
                )
            elif outcome == "refused":
                database.execute(
                    "UPDATE trace_outbox SET refused_calls = ? WHERE id = ?",
                    (json.dumps(call_ids), waiting.id),
                )
        else:
            queue_deletion(database, [trace_id], now=now)


def queue_card_presses(database: sqlite3.Connection, *, now: float) -> int:
    """Queue each card press a run's Trace keeps that Langfuse has yet to get, one 'tool' item
    each, oldest first. Only a final record goes (one Atlas can't tell went yet changes); only
    once its run ended and the run's own copy no longer waits, so the press's parent, the run's
    root span, reaches Langfuse first. A run whose copy Langfuse refused holds nothing back: its
    presses go to its trace without it rather than wait on its retry. A press waiting already,
    refused or given up on is passed over. Returns how many it queued."""
    with transaction(database):
        return database.execute(
            "INSERT OR IGNORE INTO trace_outbox (what, run_id, call_id, queued_at, next_at)"
            " SELECT 'tool', pressed.run_id, pressed.call_id, ?, ? FROM trace_tool_calls pressed"
            " JOIN runs ON runs.id = pressed.run_id"
            " WHERE pressed.copied_at IS NULL AND pressed.call_id LIKE 'card:%'"
            " AND CASE WHEN json_valid(pressed.output)"
            " THEN json_extract(pressed.output, '$.final') END"
            " AND runs.ended_at IS NOT NULL"
            " AND NOT EXISTS (SELECT 1 FROM trace_outbox WHERE what = 'run'"
            " AND trace_outbox.run_id = pressed.run_id AND refused_at IS NULL)"
            " AND NOT EXISTS (SELECT 1 FROM trace_outbox WHERE what = 'tool'"
            " AND trace_outbox.run_id = pressed.run_id AND trace_outbox.call_id = pressed.call_id)"
            " ORDER BY pressed.ended_at LIMIT ?",
            (now, now, _EACH_DELETION),
        ).rowcount


def after_tool_export(
    database: sqlite3.Connection,
    run_id: str,
    call_id: str,
    *,
    at: float,
    now: float,
    outcome: Outcome,
) -> None:
    """Fence a card press's export into its run's trace: the press copied once Langfuse took it or
    may have, so it is never queued again; the run's trace noted sent for its expiry. A run gone
    with its session meanwhile deletes the trace."""
    with transaction(database):
        if database.execute("SELECT 1 FROM runs WHERE id = ?", (run_id,)).fetchone() is None:
            queue_deletion(database, [run_id], now=now)
            return
        copied(database, run_id, at=at, uncertain_at=now if outcome == "maybe_taken" else None)
        if outcome in ("taken", "maybe_taken"):
            database.execute(
                "UPDATE trace_tool_calls SET copied_at = ? WHERE run_id = ? AND call_id = ?",
                (now, run_id, call_id),
            )


def queue_score(database: sqlite3.Connection, run_id: str, mark: str, *, now: float) -> None:
    """Queue the run's mark, as it is when sent, to reach Langfuse as a score."""
    with transaction(database):
        database.execute(
            "INSERT INTO trace_outbox (what, run_id, mark, queued_at, next_at)"
            " VALUES ('score', ?, ?, ?, ?)",
            (run_id, mark, now, now),
        )


def queue_deletion(database: sqlite3.Connection, trace_ids: list[str], *, now: float) -> None:
    """Queue Langfuse traces the rep deleted, and their test items; anything of theirs still
    waiting to be sent is dropped."""
    if not trace_ids:
        return
    with transaction(database):
        source_marks = ",".join("?" * len(trace_ids))
        experiments = [
            trace_id
            for (trace_id,) in database.execute(
                f"SELECT trace_id FROM trace_experiments WHERE source_run_id IN ({source_marks})",
                trace_ids,
            )
        ]
        database.execute(
            f"DELETE FROM trace_experiments WHERE source_run_id IN ({source_marks})", trace_ids
        )
        trace_ids = sorted(set(trace_ids + experiments))
        marks = ",".join("?" * len(trace_ids))
        database.execute(
            f"DELETE FROM trace_outbox WHERE what IN ('run', 'score', 'tool')"
            f" AND run_id IN ({marks})",
            trace_ids,
        )
        database.execute(f"DELETE FROM trace_copies WHERE trace_id IN ({marks})", trace_ids)
        for start in range(0, len(trace_ids), _EACH_DELETION):
            # Due at once, whatever clock the next copy runs on.
            database.execute(
                "INSERT INTO trace_outbox (what, trace_ids, queued_at, next_at)"
                " VALUES ('delete', ?, ?, 0)",
                (json.dumps(trace_ids[start : start + _EACH_DELETION]), now),
            )


def experiment(
    database: sqlite3.Connection, source_run_id: str, trace_id: str, *, now: float
) -> bool:
    """Track an experiment before sending it, including uncertain sends. False if the rep
    deleted its source while it was rerun; that result must never be exported."""
    with transaction(database):
        if database.execute("SELECT 1 FROM runs WHERE id = ?", (source_run_id,)).fetchone() is None:
            return False
        database.execute(
            "INSERT INTO trace_experiments (trace_id, source_run_id, created_at) VALUES (?, ?, ?)",
            (trace_id, source_run_id, now),
        )
        copied(database, trace_id, at=now)
    return True


def after_run_export(
    database: sqlite3.Connection,
    source_run_id: str,
    trace_id: str,
    *,
    at: float | None,
    now: float,
    uncertain: bool = False,
) -> None:
    """Fence a completed or uncertain export against source deletion. A deletion already
    drained during the send must be queued again, after any late ingestion can have arrived.
    `at` is None for saved dataset items, which have no timed expiry; `uncertain` counts the
    copy as possibly missing (`maybe_missing`)."""
    with transaction(database):
        if database.execute("SELECT 1 FROM runs WHERE id = ?", (source_run_id,)).fetchone():
            if at is not None:
                copied(database, trace_id, at=at, uncertain_at=now if uncertain else None)
        else:
            queue_deletion(database, sorted({source_run_id, trace_id}), now=now)


def after_job_export(
    database: sqlite3.Connection,
    call_ids: list[str],
    trace_id: str,
    *,
    at: float,
    now: float,
    uncertain: bool = False,
) -> None:
    """Fence a job export against Forget everything using the exact calls exported, so new
    calls in the same still-running job cannot revive a deleted generation."""
    with transaction(database):
        if call_ids and all(
            database.execute("SELECT 1 FROM trace_calls WHERE id = ?", (call_id,)).fetchone()
            for call_id in call_ids
        ):
            copied(database, trace_id, at=at, uncertain_at=now if uncertain else None)
        else:
            queue_deletion(database, [trace_id], now=now)


def copied(
    database: sqlite3.Connection, trace_id: str, *, at: float, uncertain_at: float | None = None
) -> None:
    """Note a trace as sent, for its expiry 90 days after `at`, when what it holds happened (a
    run sent late goes as soon as its 90 days are up, not 90 days after it was sent). With
    `uncertain_at`, a send to it then may not have arrived (its answer was lost), which it keeps
    while the copy is kept."""
    with transaction(database):
        database.execute(
            "INSERT INTO trace_copies (trace_id, sent_at, uncertain_at) VALUES (?, ?, ?)"
            " ON CONFLICT (trace_id) DO UPDATE SET sent_at = excluded.sent_at,"
            " uncertain_at = coalesce(excluded.uncertain_at, trace_copies.uncertain_at)",
            (trace_id, at, uncertain_at),
        )


def maybe_missing(database: sqlite3.Connection, *, since: float, until: float) -> int:
    """How many copies a send whose answer was lost reached in [since, until): Langfuse may be
    missing what it carried, which is never sent again."""
    (count,) = database.execute(
        "SELECT count(*) FROM trace_copies WHERE uncertain_at >= ? AND uncertain_at < ?",
        (since, until),
    ).fetchone()
    return int(count)


def queue_expired(database: sqlite3.Connection, *, now: float) -> int:
    """Queue the copies sent over 90 days ago for deletion from Langfuse, their test items kept;
    returns how many."""
    with transaction(database):
        expired = [
            trace_id
            for (trace_id,) in database.execute(
                "SELECT trace_id FROM trace_copies WHERE sent_at < ? ORDER BY sent_at LIMIT ?",
                (now - KEPT_THERE, _EACH_DELETION),
            )
        ]
        if expired:
            marks = ",".join("?" * len(expired))
            database.execute(f"DELETE FROM trace_copies WHERE trace_id IN ({marks})", expired)
            database.execute(f"DELETE FROM trace_experiments WHERE trace_id IN ({marks})", expired)
            database.execute(
                "INSERT INTO trace_outbox (what, trace_ids, queued_at, next_at)"
                " VALUES ('expire', ?, ?, ?)",
                (json.dumps(expired), now, now),
            )
    return len(expired)


def due(database: sqlite3.Connection, *, now: float, limit: int) -> list[Waiting]:
    """What is due now, oldest first; a refused item is never due until retried."""
    rows = database.execute(
        "SELECT id, what, run_id, job_run_id, trace_ids, attempts, mark, coding_job_id, call_id"
        " FROM trace_outbox WHERE next_at <= ? AND refused_at IS NULL ORDER BY id LIMIT ?",
        (now, limit),
    ).fetchall()
    return [
        Waiting(row_id, what, run_id, job_run_id, json.loads(ids or "[]"), attempts, *rest)
        for row_id, what, run_id, job_run_id, ids, attempts, *rest in rows
    ]


def sent(database: sqlite3.Connection, waiting: Waiting) -> None:
    with transaction(database):
        database.execute("DELETE FROM trace_outbox WHERE id = ?", (waiting.id,))


def failed(database: sqlite3.Connection, waiting: Waiting, error: str, *, now: float) -> None:
    """Try it again later: 30 seconds after the first failure, twice as long after each."""
    wait = min(_FIRST_WAIT * 2**waiting.attempts, _LONGEST_WAIT)
    with transaction(database):
        database.execute(
            "UPDATE trace_outbox SET attempts = attempts + 1, next_at = ?, last_error = ?"
            " WHERE id = ?",
            (now + wait, trace_texts.scrubbed(error)[:500], waiting.id),
        )


def refuse(database: sqlite3.Connection, waiting: Waiting, error: str, *, now: float) -> None:
    """Set it aside: Langfuse said it can never take it as it is."""
    with transaction(database):
        database.execute(
            "UPDATE trace_outbox SET attempts = attempts + 1, refused_at = ?, last_error = ?"
            " WHERE id = ?",
            (now, trace_texts.scrubbed(error)[:500], waiting.id),
        )


@dataclass(frozen=True)
class Refused:
    """One item Langfuse refused, with what it answered."""

    id: int
    what: str
    run_id: str | None
    refused_at: float
    error: str


def refused(database: sqlite3.Connection) -> list[Refused]:
    """What Langfuse refused, oldest first."""
    rows = database.execute(
        "SELECT id, what, run_id, refused_at, coalesce(last_error, '') FROM trace_outbox"
        " WHERE refused_at IS NOT NULL ORDER BY id"
    ).fetchall()
    return [Refused(*row) for row in rows]


def retry(database: sqlite3.Connection, item: int | None = None, *, now: float) -> int:
    """Send refused items again at the next copy (`item`, or all); returns how many."""
    with transaction(database):
        return database.execute(
            "UPDATE trace_outbox SET refused_at = NULL, refused_calls = NULL, attempts = 0,"
            " next_at = ? WHERE refused_at IS NOT NULL AND (? IS NULL OR id = ?)",
            (now, item, item),
        ).rowcount


# The refused items `discard` gives up on: `item`, or all.
_GIVEN_UP = "trace_outbox.refused_at IS NOT NULL AND (? IS NULL OR trace_outbox.id = ?)"


def discard(database: sqlite3.Connection, item: int | None = None) -> int:
    """Give up on refused items (`item`, or all); returns how many. A side call, the calls a
    coding job's refused export carried (not the job's calls made since) and a card's press given
    up on are noted copied at -1 (never taken), so the worker never queues them again."""
    with transaction(database):
        database.execute(
            f"UPDATE trace_calls SET copied_at = -1 WHERE {_SIDE} AND (id IN (SELECT call_id"
            f" FROM trace_outbox WHERE what = 'side' AND {_GIVEN_UP}) OR id IN (SELECT"
            " carried.value FROM trace_outbox, json_each(trace_outbox.refused_calls) AS carried"
            f" WHERE what = 'coding_job' AND {_GIVEN_UP}))",
            (item, item, item, item),
        )
        database.execute(
            "UPDATE trace_tool_calls SET copied_at = -1 WHERE copied_at IS NULL"
            " AND EXISTS (SELECT 1 FROM trace_outbox WHERE what = 'tool'"
            " AND trace_outbox.run_id = trace_tool_calls.run_id"
            f" AND trace_outbox.call_id = trace_tool_calls.call_id AND {_GIVEN_UP})",
            (item, item),
        )
        return database.execute(
            "DELETE FROM trace_outbox WHERE refused_at IS NOT NULL AND (? IS NULL OR id = ?)",
            (item, item),
        ).rowcount


# How a failure Langfuse answered as too large reads in `last_error` (`LangfuseUnavailable`).
_TOO_LARGE = "Langfuse answered 413%"


@dataclass(frozen=True)
class Health:
    """What waits and since when, how many of those Langfuse last found too large for one
    request, what it refused and since when, and how many copies kept there may be missing what
    was sent to them (a send whose answer was lost, never sent again)."""

    waiting: int
    oldest_waiting: float | None
    too_large: int
    refused: int
    oldest_refused: float | None
    maybe_missing: int = 0


def health(database: sqlite3.Connection) -> Health:
    waiting, oldest, too_large = database.execute(
        "SELECT count(*), min(queued_at), coalesce(sum(last_error LIKE ?), 0) FROM trace_outbox"
        " WHERE refused_at IS NULL",
        (_TOO_LARGE,),
    ).fetchone()
    refused_count, oldest_refused = database.execute(
        "SELECT count(*), min(refused_at) FROM trace_outbox WHERE refused_at IS NOT NULL"
    ).fetchone()
    (missing,) = database.execute(
        "SELECT count(*) FROM trace_copies WHERE uncertain_at IS NOT NULL"
    ).fetchone()
    return Health(waiting, oldest, too_large, refused_count, oldest_refused, missing)


def backlog(database: sqlite3.Connection) -> tuple[int, float | None]:
    """How many wait (refused ones aside), and since when the oldest has."""
    count, oldest = database.execute(
        "SELECT count(*), min(queued_at) FROM trace_outbox WHERE refused_at IS NULL"
    ).fetchone()
    return count, oldest
