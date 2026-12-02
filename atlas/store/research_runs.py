"""Researches under way: one per approved research card, the list and question it covers, the
rep's balance before it, and its runs in Clay, each with the companies it covers and how far it
got. A run's Clay id is kept as soon as Clay gives it, so an engine started again carries on
checking it rather than starting it again."""

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, cast

from atlas.store.db import transaction
from atlas.store.lifecycles import RESEARCH_RUNS
from atlas.store.lifecycles import ResearchRunStatus as RunStatus

type JsonObject = dict[str, Any]


@dataclass(frozen=True)
class ResearchRun:
    part: int
    # The companies it covers, as the research's executor wrote them.
    companies: tuple[JsonObject, ...]
    status: RunStatus
    run_id: str | None
    started_at: float | None
    answered: int
    failed: int
    problem: str | None


@dataclass(frozen=True)
class Research:
    approval_id: str
    list_id: str
    question: str
    function_id: str
    balance_before: float | None
    started_at: float
    # Rows it covered dropped before Clay was asked, as people the rep left out.
    left_out: int
    runs: tuple[ResearchRun, ...]


def begin_research(
    database: sqlite3.Connection,
    approval_id: str,
    *,
    list_id: str,
    question: str,
    function_id: str,
    balance_before: float | None,
    runs: Sequence[Sequence[JsonObject]],
    left_out: int = 0,
    now: float,
) -> Research:
    """A research of `runs` (each the companies of one run, in order), none started yet, its
    `left_out` rows dropped first."""
    with transaction(database):
        database.execute(
            "INSERT INTO researches (approval_id, list_id, question, function_id,"
            " balance_before, started_at, left_out) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (approval_id, list_id, question, function_id, balance_before, now, left_out),
        )
        database.executemany(
            "INSERT INTO research_runs (approval_id, part, companies) VALUES (?, ?, ?)",
            [(approval_id, n, json.dumps(list(run))) for n, run in enumerate(runs, start=1)],
        )
    found = research_of(database, approval_id)
    assert found is not None
    return found


def research_of(database: sqlite3.Connection, approval_id: str) -> Research | None:
    found = database.execute(
        "SELECT list_id, question, function_id, balance_before, started_at, left_out"
        " FROM researches"
        " WHERE approval_id = ?",
        (approval_id,),
    ).fetchone()
    if found is None:
        return None
    runs = database.execute(
        "SELECT part, companies, status, run_id, started_at, answered, failed, problem"
        " FROM research_runs WHERE approval_id = ? ORDER BY part",
        (approval_id,),
    ).fetchall()
    return Research(approval_id, *found, runs=tuple(_run(run) for run in runs))


def researches_under_way(database: sqlite3.Connection) -> list[str]:
    """The approval cards, still `sending`, whose research has begun, oldest first."""
    found = database.execute(
        "SELECT r.approval_id FROM researches r JOIN approvals a ON a.id = r.approval_id"
        " WHERE a.status = 'sending' ORDER BY r.started_at, r.rowid"
    )
    return [str(row[0]) for row in found.fetchall()]


def record_run(
    database: sqlite3.Connection,
    approval_id: str,
    part: int,
    status: RunStatus,
    *,
    run_id: str | None = None,
    started_at: float | None = None,
    answered: int = 0,
    failed: int = 0,
    problem: str | None = None,
) -> bool:
    """How far run `part` got; a run id or start time already kept stays when none is given.
    False, changing nothing, when the run is no longer where it could move to `status` from."""
    kept = {"run_id": run_id, "started_at": started_at}
    with transaction(database):
        return RESEARCH_RUNS.move(
            database,
            approval_id,
            status,
            sets={
                **{column: value for column, value in kept.items() if value is not None},
                "answered": answered,
                "failed": failed,
                "problem": problem,
            },
            where="part=?",
            args=(part,),
        )


def _run(row: tuple[Any, ...]) -> ResearchRun:
    part, companies, status, run_id, started_at, answered, failed, problem = row
    return ResearchRun(
        part=part,
        companies=tuple(cast(list[JsonObject], json.loads(companies))),
        status=cast(RunStatus, status),
        run_id=run_id,
        started_at=started_at,
        answered=answered,
        failed=failed,
        problem=problem,
    )


def revise_waiting_run(
    database: sqlite3.Connection,
    approval_id: str,
    part: int,
    companies: Sequence[JsonObject],
    omitted_rows: int,
) -> None:
    """Persist current eligibility before starting a batch; started work is never rewritten."""
    with transaction(database):
        changed = database.execute(
            "UPDATE research_runs SET companies=? WHERE approval_id=? AND part=? "
            "AND status='waiting'",
            (json.dumps(list(companies)), approval_id, part),
        ).rowcount
        if changed and omitted_rows:
            database.execute(
                "UPDATE researches SET left_out=left_out+? WHERE approval_id=?",
                (omitted_rows, approval_id),
            )
