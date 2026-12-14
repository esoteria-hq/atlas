"""The reports background work leaves for the Coordinator, and its decisions on them
(docs/adr/2026-10-31-background-work-reports-to-a-coordinator.md)."""

import sqlite3
from dataclasses import dataclass
from typing import Literal

from atlas.store import coordinator_runs, routine_stuck, waits
from atlas.store.forgetting import Phase, Step
from atlas.store.lifecycles import COORDINATOR_REPORTS, TASKS
from atlas.store.lifecycles import CoordinatorReportStatus as Status

type Decision = Literal["show", "drop", "stuck"]
type ReportState = Literal["ready", "blocked", "failed", "dropped"]
_VALID_REPORT_STATES = frozenset({"ready", "blocked", "failed", "dropped"})

_NEWER_NEWS_REOPENS = (
    "claimed_by=CASE WHEN decision IS NULL THEN claimed_by END,"
    "number=CASE WHEN decision IS NULL THEN number END,"
    "reported_at=CASE WHEN decision IS NULL THEN reported_at ELSE excluded.reported_at END,"
    "decision=NULL,reason='',decided_at=NULL"
)
# Seconds after a Coordinator run failed before the next one starts.
RETRY_AFTER = 300.0


@dataclass(frozen=True)
class Report:
    task_id: str
    status: Status
    number: int


@dataclass(frozen=True)
class StructuredReport:
    state: ReportState
    human_action: str | None = None
    evidence_summary: str | None = None


def report(database: sqlite3.Connection, task_id: str, status: Status, now: float) -> None:
    """In the caller's transaction: this run's work waits for the Coordinator, once."""
    database.execute(
        "INSERT OR IGNORE INTO coordinator_reports(task_id,status,reported_at) VALUES(?,?,?)",
        (task_id, status, now),
    )


def report_structured(
    database: sqlite3.Connection,
    task_id: str,
    structured: StructuredReport,
    *,
    status: Status = "done",
    now: float,
) -> None:
    """In the caller's transaction: record or attach closed structured worker report fields
    (`ready | blocked | failed | dropped`, optional explicit `human_action` and `evidence_summary`)
    to `task_id`'s coordinator report."""
    if structured.state not in _VALID_REPORT_STATES:
        raise ValueError(f"Unknown report_state: {structured.state!r}")
    action = (structured.human_action or "").strip() or None
    evidence = (structured.evidence_summary or "").strip() or None
    database.execute(
        "INSERT INTO coordinator_reports"
        "(task_id,status,reported_at,report_state,human_action,evidence_summary) "
        "VALUES(?,?,?,?,?,?) ON CONFLICT(task_id) DO UPDATE SET "
        "report_state=excluded.report_state,human_action=excluded.human_action,"
        "evidence_summary=excluded.evidence_summary",
        (task_id, status, now, structured.state, action, evidence),
    )


def structured_of(database: sqlite3.Connection, task_id: str) -> StructuredReport | None:
    """The closed structured report metadata for `task_id`, or None when not set."""
    row = database.execute(
        "SELECT report_state,human_action,evidence_summary "
        "FROM coordinator_reports WHERE task_id=?",
        (task_id,),
    ).fetchone()
    if row is None or row[0] not in _VALID_REPORT_STATES:
        return None
    return StructuredReport(state=row[0], human_action=row[1], evidence_summary=row[2])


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
        f"connector=excluded.connector,question=excluded.question,{_NEWER_NEWS_REOPENS}",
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
        f"question=NULL,{_NEWER_NEWS_REOPENS} WHERE decision IS NOT NULL",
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
            "OR (t.subagent_type='brief' AND t.trigger='event')) "
            "AND NOT EXISTS (SELECT 1 FROM stuck_cards s WHERE s.task_id=t.id)",
            (task_id,),
        ).fetchone()
        is not None
    )


def dropped(database: sqlite3.Connection, task_id: str) -> bool:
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
    row = database.execute(
        "SELECT decision FROM coordinator_reports WHERE task_id=?", (task_id,)
    ).fetchone()
    return row is not None and row[0] == "show"


def forget_reasons(database: sqlite3.Connection) -> None:
    database.execute(
        "UPDATE coordinator_reports SET reason='',human_action=NULL,evidence_summary=NULL "
        "WHERE reason!='' OR human_action IS NOT NULL OR evidence_summary IS NOT NULL"
    )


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


_ROUND_AT_WORK = sorted(waits.AT_WORK - {waits.CHILDREN})


def working(database: sqlite3.Connection) -> bool:
    """Whether a Coordinator run is going, deciding on reports or doing its round: only one ever
    is. One waiting on the user (a question a round was left with, a Coordinator run paused, or a
    round whose subagent is waiting on the user) isn't going."""
    if coordinator_runs.going(database):
        return True
    marks = ",".join("?" for _ in _ROUND_AT_WORK)
    return (
        database.execute(
            f"SELECT 1 FROM tasks t WHERE t.status IN {TASKS.sql('unfinished')} "
            f"AND (t.status<>'waiting' OR t.wait_reason IN ({marks})) "
            "AND ((t.toolset='round' AND t.parent_id IS NULL) "
            "OR EXISTS(SELECT 1 FROM tasks p WHERE p.id=t.parent_id "
            "AND p.toolset='round' AND p.parent_id IS NULL)) LIMIT 1",
            _ROUND_AT_WORK,
        ).fetchone()
        is not None
    )


def paused(database: sqlite3.Connection) -> list[str]:
    going = coordinator_runs.going(database)
    return [
        row[0]
        for row in database.execute(
            "SELECT id FROM tasks WHERE status='waiting' AND toolset='coordinator'"
        )
        if row[0] not in going
    ]


def failed_lately(database: sqlite3.Connection, now: float) -> bool:
    return (
        database.execute(
            "SELECT 1 FROM tasks WHERE status='failed' AND toolset='coordinator' AND updated_at>?",
            (now - RETRY_AFTER,),
        ).fetchone()
        is not None
    )


def waiting_reports(database: sqlite3.Connection) -> list[Report]:
    """The oldest `coordinator_runs.AT_ONCE` reports no Coordinator run holds yet, numbered from 1
    in the order they came; a report from a task still running waits until its turn ends."""
    rows = database.execute(
        "SELECT r.task_id,r.status FROM coordinator_reports r "
        "LEFT JOIN tasks t ON t.id=r.task_id "
        "WHERE r.decision IS NULL AND r.claimed_by IS NULL "
        "AND COALESCE(t.status,'')<>'running' "
        "ORDER BY r.reported_at,r.task_id LIMIT ?",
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
