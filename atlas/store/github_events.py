"""GitHub telling Atlas of its changes: each GitHub connection's route behind the GitHub App's one
webhook, with the installations the server's route broker confirmed its sign-in reaches; and each
signed delivery kept as a receipt (one per delivery id, so a replay is refused), as is each thing
the user's Mac read on a coding job's pull request no webhook tells of (`api.mac_pull_requests`,
its id `mac:<job id>:<kind>:<GitHub's id>`, no connection), with, when it is
on the pull request of one of Atlas's coding jobs, the news its run is told once
(`harness.github_event_news`); and each receipt's routines started once
(`api.github_routines`). No tokens."""

import json
import sqlite3
from dataclasses import dataclass
from typing import Literal, cast
from uuid import uuid4

from atlas.store.db import transaction
from atlas.store.forgetting import Phase, Step
from atlas.store.lifecycles import TASKS

# Why news of a routine's coding job was set aside: the routine is deleted, paused, or can't run
# now (stuck, or past its end).
type SetAside = Literal["deleted", "paused", "off"]

# A routine's run a delivery starts is its occurrence `github:<delivery id>`, so a delivery starts
# a routine once however it is reached.
OCCURRENCE = "github:"


@dataclass(frozen=True)
class Route:
    connection_id: str
    route: str
    installations: tuple[str, ...]
    user_id: str


@dataclass(frozen=True)
class Receipt:
    """A signed delivery from a picked Repository, as kept; or what the user's Mac read on a coding
    job's pull request no webhook tells of (`api.mac_pull_requests`), which came through no GitHub
    connection and names its Repository by name alone."""

    connection_id: str | None
    delivery_id: str
    event: str
    action: str
    repository_id: int | None
    full_name: str
    pull_request: int | None
    head_sha: str | None
    payload: str
    # The coding job whose pull request it is on, and the news its run is told; None for both
    # when it is on no coding job's pull request, or brings it nothing.
    job_id: str | None = None
    news: str | None = None


@dataclass(frozen=True)
class News:
    """News not yet told, for the job's run: the task to tell it, and whether the user stopped
    the job (nothing is told of a dropped job)."""

    receipt_id: str
    job_id: str
    tell_task_id: str
    dropped: bool
    delivery_id: str


def routed(
    database: sqlite3.Connection,
    connection_id: str,
    route: str,
    installations: tuple[str, ...],
    user_id: str,
    *,
    now: float,
) -> None:
    """The route broker routed `connection_id`'s installations to `route`."""
    with transaction(database):
        database.execute(
            "INSERT INTO github_event_routes(connection_id,route,installations,user_id,routed_at)"
            " VALUES(?,?,?,?,?) ON CONFLICT(connection_id) DO UPDATE SET route=excluded.route,"
            " installations=excluded.installations, user_id=excluded.user_id,"
            " routed_at=excluded.routed_at",
            (connection_id, route, json.dumps(list(installations)), user_id, now),
        )


def route_of(database: sqlite3.Connection, connection_id: str) -> Route | None:
    return _route(database, "connection_id", connection_id)


def at(database: sqlite3.Connection, route: str) -> Route | None:
    """The connection whose route `route` is."""
    return _route(database, "route", route)


def unrouted(database: sqlite3.Connection, connection_id: str) -> None:
    with transaction(database):
        database.execute("DELETE FROM github_event_routes WHERE connection_id=?", (connection_id,))


def _route(database: sqlite3.Connection, column: str, value: str) -> Route | None:
    row = database.execute(
        f"SELECT connection_id,route,installations,user_id FROM github_event_routes "
        f"WHERE {column}=?",
        (value,),
    ).fetchone()
    if row is None:
        return None
    installations = cast(list[str], json.loads(row[2]))
    return Route(row[0], row[1], tuple(installations), row[3])


def receive(database: sqlite3.Connection, receipt: Receipt, *, now: float) -> bool:
    """Keep the delivery; False, keeping nothing, for one already kept."""
    with transaction(database):
        return (
            database.execute(
                "INSERT OR IGNORE INTO github_event_receipts(id,connection_id,delivery_id,event,"
                "action,repository_id,full_name,pull_request,head_sha,payload,received_at,job_id,"
                "news,tell_task_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,"
                "(SELECT task_id FROM coding_jobs WHERE job_id=?))",
                (
                    uuid4().hex,
                    receipt.connection_id,
                    receipt.delivery_id,
                    receipt.event,
                    receipt.action,
                    receipt.repository_id,
                    receipt.full_name,
                    receipt.pull_request,
                    receipt.head_sha,
                    receipt.payload,
                    now,
                    receipt.job_id,
                    receipt.news,
                    receipt.job_id,
                ),
            ).rowcount
            == 1
        )


def told_of_commit(database: sqlite3.Connection, job_id: str, head_sha: str) -> bool:
    """Whether the job's run already has news of a failing check on `head_sha`."""
    return bool(
        database.execute(
            "SELECT 1 FROM github_event_receipts WHERE job_id=? AND head_sha=? "
            "AND news IS NOT NULL AND event='check_run'",
            (job_id, head_sha),
        ).fetchone()
    )


def untold(database: sqlite3.Connection) -> list[News]:
    """Every news not yet told, oldest first."""
    rows = database.execute(
        "SELECT r.id,r.job_id,COALESCE(r.tell_task_id,j.task_id),j.dropped,r.delivery_id "
        "FROM github_event_receipts r JOIN coding_jobs j ON j.job_id=r.job_id "
        "WHERE r.news IS NOT NULL AND r.told=0 ORDER BY r.received_at,r.rowid"
    ).fetchall()
    return [
        News(receipt, job, task, bool(dropped), delivery)
        for receipt, job, task, dropped, delivery in rows
    ]


def tell(database: sqlite3.Connection, receipt_ids: list[str], task_id: str) -> None:
    """The news of `receipt_ids` is `task_id`'s run's to hear. In the caller's transaction."""
    database.executemany(
        "UPDATE github_event_receipts SET tell_task_id=? WHERE id=? AND told=0",
        [(task_id, receipt) for receipt in receipt_ids],
    )


def set_aside(
    database: sqlite3.Connection, receipt_ids: list[str], because: SetAside | None = None
) -> None:
    """Nobody is told this news (the user stopped the job, or nobody can follow it up); `because`
    the routine whose run launched the job is deleted, paused or off, kept for the Trail. In the
    caller's transaction."""
    database.executemany(
        "UPDATE github_event_receipts SET told=1, set_aside=? WHERE id=?",
        [(because, r) for r in receipt_ids],
    )


@dataclass(frozen=True)
class SetAsideNews:
    """News of a routine's coding job nobody was told, as the Trail shows it."""

    receipt_id: str
    job_id: str
    because: SetAside
    received_at: float


def set_aside_for_routines(database: sqlite3.Connection) -> list[SetAsideNews]:
    """Each news set aside because the routine whose run launched its job is deleted, paused or
    off, oldest first."""
    rows = database.execute(
        "SELECT id,job_id,set_aside,received_at FROM github_event_receipts "
        "WHERE set_aside IS NOT NULL AND job_id IS NOT NULL ORDER BY received_at,rowid"
    ).fetchall()
    return [SetAsideNews(r, job, cast(SetAside, why), at) for r, job, why, at in rows]


def take_news(database: sqlite3.Connection, task_id: str) -> list[str]:
    """The news `task_id`'s run hasn't been told, oldest first, now counted as told. Call it inside
    the transaction that writes it into the conversation."""
    rows = database.execute(
        "SELECT id,news FROM github_event_receipts WHERE tell_task_id=? AND news IS NOT NULL "
        "AND told=0 ORDER BY received_at,rowid",
        (task_id,),
    ).fetchall()
    database.executemany(
        "UPDATE github_event_receipts SET told=1 WHERE id=?", [(row[0],) for row in rows]
    )
    return [str(news) for _id, news in rows]


def woke_atlas(database: sqlite3.Connection, task_id: str) -> bool:
    """Whether GitHub's news of a coding job started or reached `task_id` (a root task), a turn of
    Atlas's own, so its words are never the user's. A turn the user started that hears the news
    stays theirs; a routine's run a delivery started is read by its occurrence (`OCCURRENCE`)."""
    return (
        database.execute(
            "SELECT 1 FROM github_event_receipts r JOIN tasks t ON t.id=r.tell_task_id"
            " JOIN messages m ON m.id=t.message_id WHERE r.tell_task_id=?"
            " AND r.set_aside IS NULL AND json_extract(m.display_metadata,'$.from_atlas')"
            " LIMIT 1",
            (task_id,),
        ).fetchone()
        is not None
    )


@dataclass(frozen=True)
class Kept:
    """A kept delivery as a routine's trigger reads it; one the user's Mac read has no connection
    and no Repository number, so no routine's trigger matches it."""

    id: str
    connection_id: str | None
    delivery_id: str
    event: str
    action: str
    repository_id: int | None
    full_name: str
    payload: str
    received_at: float


def for_routines(database: sqlite3.Connection) -> list[Kept]:
    """The deliveries no routine has been looked for yet, oldest first."""
    rows = database.execute(
        "SELECT id,connection_id,delivery_id,event,action,repository_id,full_name,payload,"
        "received_at FROM github_event_receipts WHERE routines_at IS NULL "
        "ORDER BY received_at,rowid"
    ).fetchall()
    return [Kept(*row) for row in rows]


def delivered(database: sqlite3.Connection, delivery_id: str) -> Kept | None:
    row = database.execute(
        "SELECT id,connection_id,delivery_id,event,action,repository_id,full_name,payload,"
        "received_at FROM github_event_receipts WHERE delivery_id=?",
        (delivery_id,),
    ).fetchone()
    return Kept(*row) if row else None


def routines_looked_for(database: sqlite3.Connection, receipt_id: str, *, now: float) -> None:
    """The routines `receipt_id` starts were started. In the caller's transaction."""
    database.execute("UPDATE github_event_receipts SET routines_at=? WHERE id=?", (now, receipt_id))


# The routine runs a pull request's close started, or joined while they waited: `ended_by`,
# `closing_run` and `closes_ended` must agree on which runs these are.
_CLOSE_RUNS = (
    "(SELECT routine_id,task_id,occurrence FROM routine_runs UNION ALL SELECT routine_id,task_id,"
    "occurrence FROM routine_run_changes) run JOIN github_event_receipts g "
    "ON run.occurrence='github:'||g.delivery_id AND g.event='pull_request' AND g.action='closed' "
    "JOIN routines r ON r.id=run.routine_id"
)


def ended_by(database: sqlite3.Connection) -> list[tuple[str, str]]:
    """(routine id, delivery id) for each routine not deleted whose run a pull request's close
    (merged or not) started, or joined while it waited, once that run has ended and its card
    isn't stuck, and that the close hasn't ended yet (`ended`). A failed run's stuck card waits
    for the user: its Try again runs the close again, and its Stop, or the routine's, ends it."""
    rows = database.execute(
        f"SELECT DISTINCT run.routine_id,g.delivery_id FROM {_CLOSE_RUNS} "
        "JOIN tasks t ON t.id=run.task_id WHERE r.deleted=0 "
        f"AND t.status IN {TASKS.sql('finished')} "
        "AND NOT EXISTS (SELECT 1 FROM stuck_cards s WHERE s.task_id=run.task_id) "
        "AND NOT EXISTS (SELECT 1 FROM github_routine_ends e WHERE e.routine_id=run.routine_id "
        "AND e.delivery_id=g.delivery_id)"
    ).fetchall()
    return [(str(routine), str(delivery)) for routine, delivery in rows]


def closing_run(database: sqlite3.Connection, task_id: str) -> bool:
    """Whether `task_id` is the run a pull request's close started, or joined, on a routine
    watching that one pull request: its last, which nothing runs again."""
    return (
        database.execute(
            f"SELECT 1 FROM {_CLOSE_RUNS} WHERE run.task_id=? "
            "AND json_extract(r.trigger_json,'$.pr') IS NOT NULL",
            (task_id,),
        ).fetchone()
        is not None
    )


def ended(database: sqlite3.Connection, routine_id: str, delivery_id: str, *, now: float) -> None:
    """The close `delivery_id` ended the routine, or was found not to: never looked at again, so
    a routine the user restores stays."""
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO github_routine_ends(routine_id,delivery_id,ended_at) "
            "VALUES(?,?,?)",
            (routine_id, delivery_id, now),
        )


def closes_ended(database: sqlite3.Connection, routine_id: str, *, now: float) -> None:
    """Each close already delivered to the routine ended it (`ended`): the user deleted it, so
    a routine they restore stays, whatever its close's run was doing. In the caller's
    transaction."""
    database.execute(
        "INSERT OR IGNORE INTO github_routine_ends(routine_id,delivery_id,ended_at) "
        f"SELECT DISTINCT run.routine_id,g.delivery_id,? FROM {_CLOSE_RUNS} "
        "WHERE run.routine_id=?",
        (now, routine_id),
    )


def last_received(database: sqlite3.Connection, connection_id: str) -> float | None:
    row = database.execute(
        "SELECT max(received_at) FROM github_event_receipts WHERE connection_id=?",
        (connection_id,),
    ).fetchone()
    return row[0] if row else None


def forget_told(database: sqlite3.Connection) -> None:
    """Forget what each delivery said, but its id, so a replay is still refused; news not yet told
    keeps its words to tell: the user's Forget everything."""
    with transaction(database):
        database.execute(
            "UPDATE github_event_receipts SET payload='', news=CASE WHEN told=0 THEN news END "
            "WHERE news IS NULL OR told=1"
        )


FORGETTING = (
    Step(
        "GitHub deliveries",
        Phase.AFTER_THE_SESSIONS,
        lambda forgetting: forget_told(forgetting.database),
    ),
)
