"""The reports background work leaves for the Coordinator, and its decisions on them
(docs/adr/2026-10-31-background-work-reports-to-a-coordinator.md). A report waits until one
Coordinator run claims it with the oldest waiting (`coordinator_runs.AT_ONCE`), numbered in the
order they came; a claimed report is decided once, by that run's call or, left undecided when it
ends, as drafted; a run that failed, was stopped or paused on the user gives its undecided reports
back. A decided report whose run later sticks or fails waits for a decision again."""

import sqlite3
from dataclasses import dataclass
from typing import Literal

from atlas.store import coordinator_runs, routine_stuck
from atlas.store.forgetting import Phase, Step
from atlas.store.lifecycles import COORDINATOR_REPORTS, TASKS
from atlas.store.lifecycles import CoordinatorReportStatus as Status

type Decision = Literal["show", "drop", "stuck"]

# A report's newer news, set over its row: a decided report is undecided and unclaimed again, as
# newly reported; an undecided one stays where it is (`excluded` is the new row, the rest the old).
_UNDECIDED = (
    "claimed_by=CASE WHEN decision IS NULL THEN claimed_by END,"
    "number=CASE WHEN decision IS NULL THEN number END,"
    "reported_at=CASE WHEN decision IS NULL THEN reported_at ELSE excluded.reported_at END,"
    "decision=NULL,reason='',decided_at=NULL"
)
# How long after a Coordinator run failed the next one starts, so a failure that repeats costs a
# model call every few minutes, not every pass.
RETRY_AFTER = 300.0


@dataclass(frozen=True)
class Report:
    task_id: str
    status: Status
    number: int


def report(database: sqlite3.Connection, task_id: str, status: Status, now: float) -> None:
    """In the caller's transaction: this run's work waits for the Coordinator, once."""
    database.execute(
        "INSERT OR IGNORE INTO coordinator_reports(task_id,status,reported_at) VALUES(?,?,?)",
        (task_id, status, now),
    )


def stuck(
    database: sqlite3.Connection,
    task_id: str,
    blocker: routine_stuck.Stuck,
    now: float,
) -> None:
    """In the caller's transaction: this run can't go on without the user; its report is stuck,
    with the blocker and its one fix, the newest kept while undecided. A report already decided
    (shown, the user said yes, and the run went on) waits for the Coordinator again."""
    database.execute(
        "INSERT INTO coordinator_reports(task_id,status,reported_at,stuck_reason,stuck_fix,"
        "connector,question) VALUES(?,'stuck',?,?,?,?,?) ON CONFLICT(task_id) DO UPDATE SET "
        "status='stuck',stuck_reason=excluded.stuck_reason,stuck_fix=excluded.stuck_fix,"
        f"connector=excluded.connector,question=excluded.question,{_UNDECIDED}",
        (task_id, now, blocker.reason, blocker.fix, blocker.connector, blocker.question),
    )


def failed(
    database: sqlite3.Connection, task_id: str, blocker: routine_stuck.Stuck, now: float
) -> None:
    """In the caller's transaction: this run failed again, as the one before it did; its report
    is failed, with what the user's fix (Try again) would be. One undecided keeps what it said;
    one already decided waits for the Coordinator again."""
    database.execute(
        "INSERT INTO coordinator_reports(task_id,status,reported_at,stuck_reason,stuck_fix) "
        "VALUES(?,'failed',?,?,?) ON CONFLICT(task_id) DO UPDATE SET status='failed',"
        "stuck_reason=excluded.stuck_reason,stuck_fix=excluded.stuck_fix,connector=NULL,"
        f"question=NULL,{_UNDECIDED} WHERE decision IS NOT NULL",
        (task_id, now, blocker.reason, blocker.fix),
    )


def blocker(database: sqlite3.Connection, task_id: str) -> routine_stuck.Stuck | None:
    """What a stuck or failed report says blocks its routine; None for any other report."""
    row = database.execute(
        "SELECT stuck_reason,stuck_fix,connector,question FROM coordinator_reports "
        f"WHERE task_id=? AND status IN {COORDINATOR_REPORTS.sql('blocked')}",
        (task_id,),
    ).fetchone()
    return routine_stuck.Stuck(*row) if row else None


def answered(database: sqlite3.Connection, task_id: str, answer: str, now: float) -> None:
    """In the caller's transaction: the user answered what this stuck run asked; its report
    waits for the Coordinator again, to write the answer into the routine's instruction."""
    COORDINATOR_REPORTS.move(
        database,
        task_id,
        "answered",
        sets={
            "answer": answer,
            "decision": None,
            "reason": "",
            "decided_at": None,
            "claimed_by": None,
            "number": None,
            "reported_at": now,
        },
    )


def answer_of(database: sqlite3.Connection, task_id: str) -> tuple[str, str] | None:
    """An answered report's question and the user's answer."""
    row = database.execute(
        "SELECT question,answer FROM coordinator_reports WHERE task_id=? AND status='answered'",
        (task_id,),
    ).fetchone()
    return (row[0] or "", row[1] or "") if row else None


def reported(database: sqlite3.Connection, task_id: str) -> bool:
    return (
        database.execute("SELECT 1 FROM coordinator_reports WHERE task_id=?", (task_id,)).fetchone()
        is not None
    )


def holds(database: sqlite3.Connection, task_id: str) -> bool:
    """Whether this work's card waits on the Coordinator, including while it is still being
    prepared before its report is recorded. An unreported stuck card keeps its own delivery."""
    row = database.execute(
        "SELECT decision FROM coordinator_reports WHERE task_id=?", (task_id,)
    ).fetchone()
    if row is not None:
        return row[0] != "show"
    return (
        database.execute(
            "SELECT 1 FROM tasks t JOIN execution_cards c ON c.task_id=t.id WHERE t.id=? "
            "AND (t.subagent_type IN ('routineRun','openItemCheck') "
            # A brief the user asked for (a chat's, or Run it now) shows at once.
            "OR (t.subagent_type='brief' AND t.trigger='event')) "
            "AND NOT EXISTS (SELECT 1 FROM stuck_cards s WHERE s.task_id=t.id)",
            (task_id,),
        ).fetchone()
        is not None
    )


def dropped(database: sqlite3.Connection, task_id: str) -> bool:
    """Whether the Coordinator dropped this work, or its run said it brings nothing new."""
    row = database.execute(
        "SELECT decision FROM coordinator_reports WHERE task_id=?", (task_id,)
    ).fetchone()
    return row is not None and row[0] == "drop"


def take_back_drop(database: sqlite3.Connection, task_id: str) -> None:
    """In the caller's transaction: forget the drop a run recorded of itself while it runs (a
    brief that said it was quiet, then that it isn't), so its report reaches the Coordinator when
    it ends. A Coordinator's own decision, on a report it claimed, stays."""
    database.execute(
        "DELETE FROM coordinator_reports WHERE task_id=? AND decision='drop'"
        " AND claimed_by IS NULL",
        (task_id,),
    )


def shown(database: sqlite3.Connection, task_id: str) -> bool:
    """Whether the Coordinator showed this work's card."""
    row = database.execute(
        "SELECT decision FROM coordinator_reports WHERE task_id=?", (task_id,)
    ).fetchone()
    return row is not None and row[0] == "show"


def forget_reasons(database: sqlite3.Connection) -> None:
    """In the caller's transaction: forget private justifications, keeping decisions and the
    questions, answers and blockers active work still needs."""
    database.execute("UPDATE coordinator_reports SET reason='' WHERE reason!=''")


def held_because(database: sqlite3.Connection, task_id: str) -> str | None:
    """Why this work's card isn't in front of the user on the Coordinator's account, for its Run
    outcome; None when the Coordinator showed it or it never waited on it."""
    row = database.execute(
        "SELECT decision,reason FROM coordinator_reports WHERE task_id=?", (task_id,)
    ).fetchone()
    if row is None or row[0] == "show":
        return None
    if row[0] == "drop":
        return f"the Coordinator dropped it: {row[1]}"
    if row[0] == "stuck":
        return None
    return "it waits for the Coordinator"


def working(database: sqlite3.Connection) -> bool:
    """Whether a Coordinator run is going, deciding on reports or doing its round: only one ever
    is. One waiting on the user (a question a round was left with, a Coordinator run paused)
    isn't going."""
    return bool(coordinator_runs.going(database)) or (
        database.execute(
            "SELECT 1 FROM tasks WHERE toolset='round' AND parent_id IS NULL AND "
            f"(status IN {TASKS.sql('going')} OR (status='waiting' AND wait_reason='children'))"
        ).fetchone()
        is not None
    )


def paused(database: sqlite3.Connection) -> list[str]:
    """The Coordinator runs left waiting on the user (a provider that stayed down, a stall): the
    user never sees one, so nothing would carry it on."""
    going = coordinator_runs.going(database)
    return [
        row[0]
        for row in database.execute(
            "SELECT id FROM tasks WHERE status='waiting' AND toolset='coordinator'"
        )
        if row[0] not in going
    ]


def failed_lately(database: sqlite3.Connection, now: float) -> bool:
    """Whether a Coordinator run failed less than `RETRY_AFTER` ago."""
    return (
        database.execute(
            "SELECT 1 FROM tasks WHERE status='failed' AND toolset='coordinator' AND updated_at>?",
            (now - RETRY_AFTER,),
        ).fetchone()
        is not None
    )


def waiting_reports(database: sqlite3.Connection) -> list[Report]:
    """The oldest `coordinator_runs.AT_ONCE` reports no Coordinator run holds yet, numbered from 1
    in the order they came."""
    rows = database.execute(
        "SELECT task_id,status FROM coordinator_reports WHERE decision IS NULL "
        "AND claimed_by IS NULL ORDER BY reported_at,task_id LIMIT ?",
        (coordinator_runs.AT_ONCE,),
    ).fetchall()
    return [Report(row[0], row[1], number) for number, row in enumerate(rows, 1)]


def claim(database: sqlite3.Connection, coordinator_id: str, reports: list[Report]) -> None:
    """In the caller's transaction: these reports are this Coordinator run's, by their numbers."""
    database.executemany(
        "UPDATE coordinator_reports SET claimed_by=?,number=? WHERE task_id=?",
        [(coordinator_id, each.number, each.task_id) for each in reports],
    )


def claimed(database: sqlite3.Connection, coordinator_id: str, number: int) -> Report | None:
    """The report this Coordinator run holds under `number`, while it is still undecided."""
    row = database.execute(
        "SELECT task_id,status,number FROM coordinator_reports WHERE claimed_by=? AND number=? "
        "AND decision IS NULL",
        (coordinator_id, number),
    ).fetchone()
    return Report(*row) if row else None


def decide(
    database: sqlite3.Connection, task_id: str, decision: Decision, reason: str, now: float
) -> None:
    database.execute(
        "UPDATE coordinator_reports SET decision=?,reason=?,decided_at=? WHERE task_id=?",
        (decision, reason, now, task_id),
    )


def ended(database: sqlite3.Connection) -> list[tuple[str, str]]:
    """The Coordinator runs that ended still holding undecided reports, with how they ended."""
    going = coordinator_runs.going(database)
    return [
        (row[0], row[1])
        for row in database.execute(
            "SELECT DISTINCT t.id,t.status FROM coordinator_reports r JOIN tasks t "
            "ON t.id=r.claimed_by WHERE r.decision IS NULL"
        )
        if row[0] not in going
    ]


def undecided(database: sqlite3.Connection, coordinator_id: str) -> list[str]:
    return [
        row[0]
        for row in database.execute(
            "SELECT task_id FROM coordinator_reports WHERE claimed_by=? AND decision IS NULL "
            "ORDER BY number",
            (coordinator_id,),
        )
    ]


def give_back(database: sqlite3.Connection, coordinator_id: str) -> None:
    """In the caller's transaction: the run's undecided reports wait for the next one."""
    database.execute(
        "UPDATE coordinator_reports SET claimed_by=NULL,number=NULL "
        "WHERE claimed_by=? AND decision IS NULL",
        (coordinator_id,),
    )


FORGETTING = (
    Step(
        "Coordinator reasons",
        Phase.AFTER_THE_SESSIONS,
        lambda forgetting: forget_reasons(forgetting.database),
    ),
)
