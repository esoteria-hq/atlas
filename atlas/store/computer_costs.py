"""Reserve bounded computer time and allocate each broker-observed interval only once."""

import sqlite3
import time
import uuid
from typing import Protocol

from atlas.store import allowances, task_suspension
from atlas.store.db import transaction
from atlas.store.lifecycles import ALLOWANCES


class ComputerUsage(Protocol):
    @property
    def machine_id(self) -> str: ...
    @property
    def seconds(self) -> float: ...
    @property
    def hour_usd(self) -> float: ...
    @property
    def out_of_hours(self) -> bool: ...


# The window of computer time each family holds while it uses the computer, renewed by each use
# near its end. It only accounts: what work actually uses is counted (`allocate`), and a window
# that closes pauses nothing (`retire_closed`).
RESERVE_SECONDS = 1200


def admit(database: sqlite3.Connection, usage: ComputerUsage) -> None:
    scope = allowances.execution_allowance.get()
    root = allowances.root_task(database, scope.task_id) if scope and scope.task_id else None
    key = root.id if root else "profile"
    now = time.time()  # noqa: TID251 - written before the clock rule
    if usage.out_of_hours:
        if root:
            task_suspension.suspend_family(database, root.id, "budget", now=now)
        raise allowances.AllowanceExceeded(
            "The cloud computer has used this month's hours, so it can't wake until the "
            "month is over."
        )
    allocate(database, usage, now)
    existing = database.execute(
        "SELECT a.reservation_id,a.expires_at,c.amount FROM computer_admissions a JOIN "
        "call_allowances c ON c.id=a.reservation_id WHERE a.key=?",
        (key,),
    ).fetchone()
    amount = usage.hour_usd * RESERVE_SECONDS / 3600
    if existing and existing[1] > now + 600 and existing[2] >= amount / 2:
        with transaction(database):
            database.execute("UPDATE computer_admissions SET used_at=? WHERE key=?", (now, key))
        return
    amount = usage.hour_usd * RESERVE_SECONDS / 3600
    token = allowances.execution_allowance.set(
        allowances.ExecutionAllowance(database, root.id if root else None)
    )
    try:
        # The old window's hold is released, so the cap doesn't count it beside its replacement,
        # and the new one held and admitted, all together: a refusal or a crash leaves the old
        # window as it was, never a hold no window owns.
        with transaction(database):
            if existing:
                _release(database, existing[0], now)
            reservation = allowances.reserve(amount, profile=database, kind=allowances.COMPUTER)
            assert reservation is not None
            database.execute(
                "INSERT INTO computer_admissions VALUES(?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET "
                "reservation_id=excluded.reservation_id,expires_at=excluded.expires_at,used_at=excluded.used_at",
                (key, root.id if root else None, reservation[1], now + RESERVE_SECONDS, now),
            )
    finally:
        allowances.execution_allowance.reset(token)


def _release(database: sqlite3.Connection, reservation: str, now: float) -> None:
    """Release a time window's hold: billed at nothing, its time billed from the broker's
    intervals instead (`allocate`)."""
    ALLOWANCES.move(
        database,
        reservation,
        "billed",
        sources=("reserved",),
        sets={"amount": 0, "actual_usd": 0, "settled_at": now},
    )


def settle_interrupted(database: sqlite3.Connection, *, now: float) -> None:
    """At start: a hold of the cloud computer's that no time window owns (its task deleted, or a
    process killed between holding it and admitting its window) is released, as an ended
    window's is; one a window owns waits for its window to end (`allocate`)."""
    with transaction(database):
        left = database.execute(
            "SELECT id FROM call_allowances WHERE status='reserved' AND kind=? AND id NOT IN "
            "(SELECT reservation_id FROM computer_admissions)",
            (allowances.COMPUTER,),
        ).fetchall()
        for (reservation,) in left:
            _release(database, reservation, now)


def allocate(database: sqlite3.Connection, usage: ComputerUsage, now: float) -> None:
    with transaction(database):
        ended = database.execute(
            "SELECT reservation_id FROM computer_admissions WHERE expires_at<=?", (now,)
        ).fetchall()
        for (reservation,) in ended:
            _release(database, reservation, now)
        previous = database.execute(
            "SELECT seconds,observed_at FROM computer_cost_checkpoint WHERE machine_id=?",
            (usage.machine_id,),
        ).fetchone()
        # Seconds that didn't move cost nothing and write nothing: the broker reports them every
        # pass, asleep or not, and a write each pass would have the page watcher read every page
        # again each second (`page_changes.STILL_EVERY`).
        if previous and usage.seconds <= previous[0]:
            return
        database.execute(
            "INSERT INTO computer_cost_checkpoint VALUES(?,?,?) ON CONFLICT(machine_id) "
            "DO UPDATE SET seconds=excluded.seconds,observed_at=excluded.observed_at",
            (usage.machine_id, usage.seconds, now),
        )
        if previous is None:
            return
        amount = (usage.seconds - previous[0]) * usage.hour_usd / 3600
        if amount <= 0:
            return
        selected = database.execute(
            "SELECT task_id,reservation_id FROM computer_admissions "
            "WHERE expires_at>? AND used_at>=?",
            (previous[1], previous[1] - 300),
        ).fetchall()
        selected = selected or [(None, None)]
        share = amount / len(selected)
        for task_id, reservation in selected:
            database.execute(
                "INSERT INTO "
                "call_allowances(id,task_id,amount,status,created_at,actual_usd,settled_at,kind) "
                "VALUES(?,?,0,'billed',?,?,?,'computer')",
                (uuid.uuid4().hex, task_id, now, share, now),
            )
            if reservation:
                database.execute(
                    "UPDATE call_allowances SET amount=MAX(0,amount-?) WHERE id=?",
                    (share, reservation),
                )


def breakdown(database: sqlite3.Connection, task_id: str | None) -> dict[str, float]:
    ids: list[str] = []
    if task_id:
        ids = [
            r[0]
            for r in database.execute(
                "WITH RECURSIVE family(id) AS (SELECT ? UNION ALL "
                "SELECT tasks.id FROM tasks JOIN family ON tasks.parent_id=family.id) "
                "SELECT id FROM family",
                (task_id,),
            )
        ]
    where = " WHERE task_id IN (" + ",".join("?" for _ in ids) + ")" if ids else ""
    return dict(
        database.execute(
            "SELECT kind,COALESCE(SUM(actual_usd),0) FROM call_allowances"
            + where
            + " GROUP BY kind",
            ids,
        )
    )


def using(database: sqlite3.Connection) -> list[str]:
    """The families holding a window of computer time: the work using the computer now."""
    return [
        row[0]
        for row in database.execute(
            "SELECT a.task_id FROM computer_admissions a JOIN tasks t ON t.id=a.task_id"
        )
    ]


def retire_admission(database: sqlite3.Connection, task_id: str, *, now: float) -> None:
    """Forget a drained time window, its hold released; further computer work must reserve a
    new one."""
    with transaction(database):
        held = database.execute(
            "SELECT reservation_id FROM computer_admissions WHERE task_id=?", (task_id,)
        ).fetchall()
        for (reservation,) in held:
            _release(database, reservation, now)
        database.execute("DELETE FROM computer_admissions WHERE task_id=?", (task_id,))


def retire_closed(database: sqlite3.Connection, now: float) -> None:
    """Forget the windows that closed with no use renewing them, after `allocate` counted their
    last use: work that stopped using the computer holds none, and goes on as it was."""
    with transaction(database):
        database.execute("DELETE FROM computer_admissions WHERE expires_at<=?", (now,))
