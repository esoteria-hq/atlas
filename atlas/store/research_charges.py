"""Research units and cost estimates recorded atomically; unknown reads retain both."""

import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, cast

from atlas import config
from atlas.store import allowances, runs, task_suspension, waits
from atlas.store.db import transaction


@dataclass(frozen=True)
class UnitPrice:
    dated: date
    usd_per_unit: float


def record(
    reservation: tuple[allowances.ExecutionAllowance, str],
    provider: str,
    connection: str,
    operation: str,
    bound: int,
    price: UnitPrice,
) -> None:
    running = runs.current.get()
    reservation[0].database.execute(
        "INSERT INTO research_charges(reservation_id,provider,connection_id,operation,"
        "unit_bound,unit_usd,rate_date,run_id) VALUES(?,?,?,?,?,?,?,?)",
        (
            reservation[1],
            provider,
            connection,
            operation,
            bound,
            price.usd_per_unit,
            price.dated.isoformat(),
            running.id if running else None,
        ),
    )


def reserve(
    database: sqlite3.Connection,
    provider: str,
    connection: str,
    operation: str,
    minimum_units: int = 1,
    *,
    clock: Callable[[], datetime],
) -> tuple[tuple[allowances.ExecutionAllowance, str], config.ResearchRate, int]:
    rate, bound = config.research_rate(provider, operation)
    if bound < minimum_units:
        raise ValueError("The configured endpoint ceiling cannot cover this requested page.")
    scope = allowances.execution_allowance.get()
    task = scope.task_id if scope else None
    root = allowances.root_task(database, task).id if task else None
    now = clock().timestamp()
    with transaction(database):
        used = database.execute(
            "SELECT COALESCE(SUM(COALESCE(r.provider_units,r.unit_bound)),0) "
            "FROM research_charges r JOIN call_allowances c ON c.id=r.reservation_id "
            "WHERE r.provider=? AND c.created_at>=?",
            (provider, now - 86400),
        ).fetchone()[0]
        family = 0
        if root:
            family = database.execute(
                "WITH RECURSIVE children(id) AS (SELECT ? UNION ALL SELECT tasks.id FROM tasks "
                "JOIN children ON tasks.parent_id=children.id) "
                "SELECT COALESCE(SUM(COALESCE(r.provider_units,r.unit_bound)),0) "
                "FROM research_charges r JOIN call_allowances c ON c.id=r.reservation_id "
                "WHERE r.provider=? AND c.task_id IN (SELECT id FROM children)",
                (root, provider),
            ).fetchone()[0]
        refused: allowances.AllowanceExceeded | None = None
        reservation = None
        if used + bound > rate.profile_day_units or family + bound > rate.task_units:
            refused = allowances.AllowanceExceeded(
                "Research provider-unit allowance reached. "
                "Check the configured task/day unit bounds."
            )
            if task:
                task_suspension.suspend_family(database, task, waits.QUOTA, now=now)
        else:
            try:
                reservation = allowances.reserve(
                    bound * rate.usd_per_unit,
                    profile=allowances.ExecutionAllowance(database, None, clock),
                    kind="paid_tool",
                )
            except allowances.AllowanceExceeded as error:
                refused = error
        if reservation is not None:
            price = UnitPrice(rate.dated, rate.usd_per_unit)
            record(reservation, provider, connection, operation, bound, price)
    if refused is not None:
        raise refused
    assert reservation is not None
    return reservation, rate, bound


def settle(
    reservation: tuple[allowances.ExecutionAllowance, str],
    units: object,
    rate: config.ResearchRate | UnitPrice,
    bound: int,
) -> dict[str, Any]:
    known = isinstance(units, int) and not isinstance(units, bool) and 0 <= units <= bound
    actual = cast(int, units) if known else None
    usage: dict[str, Any] = {
        "provider_units": units if known else None,
        "reserved_units": 0 if known else bound,
        "estimated_usd": actual * rate.usd_per_unit if actual is not None else None,
        "rate_date": rate.dated.isoformat(),
        "status": "estimated" if known else "uncertain",
    }
    with transaction(reservation[0].database):
        if known:
            reservation[0].database.execute(
                "UPDATE research_charges SET provider_units=?,evidence=? "
                "WHERE reservation_id=? AND provider_units IS NULL",
                (units, json.dumps(usage), reservation[1]),
            )
        allowances.settle(reservation, actual * rate.usd_per_unit if actual is not None else None)
    return usage


def summary(database: sqlite3.Connection, task: str | None) -> list[dict[str, Any]]:
    ids = "SELECT id FROM tasks"
    args: tuple[str, ...] = ()
    if task:
        ids = (
            "WITH RECURSIVE children(id) AS (SELECT ? UNION ALL SELECT tasks.id FROM tasks "
            "JOIN children ON tasks.parent_id=children.id) SELECT id FROM children"
        )
        args = (task,)
    rows = database.execute(
        "SELECT r.provider,COALESCE(SUM(r.provider_units),0),"
        "SUM(CASE WHEN c.status!='billed' THEN r.unit_bound ELSE 0 END),"
        "COALESCE(SUM(c.actual_usd),0),r.rate_date FROM research_charges r "
        "JOIN call_allowances c ON c.id=r.reservation_id "
        + (f"WHERE c.task_id IN ({ids}) " if task else "")
        + "GROUP BY r.provider,r.rate_date",
        args,
    ).fetchall()
    return [
        {
            "provider": row[0],
            "provider_units": row[1],
            "reserved_units": row[2],
            "estimated_usd": row[3],
            "rate_date": row[4],
        }
        for row in rows
    ]


def of_run(database: sqlite3.Connection, run_id: str) -> list[tuple[str, str, int, int, float]]:
    """The paid research made in run `run_id`, by provider and operation: calls, units and
    dollars, an unsettled call at the units and amount it reserved."""
    rows = database.execute(
        "SELECT r.provider,r.operation,COUNT(*),SUM(COALESCE(r.provider_units,r.unit_bound)),"
        "SUM(COALESCE(c.actual_usd,c.amount)) FROM research_charges r JOIN call_allowances c "
        "ON c.id=r.reservation_id WHERE r.run_id=? GROUP BY r.provider,r.operation ORDER BY 5 DESC",
        (run_id,),
    )
    return [(str(p), str(o), int(n), int(u), float(d)) for p, o, n, u, d in rows]
