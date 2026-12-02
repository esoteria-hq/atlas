"""What each routine's work still has in play in the user's month: the benefits of the cards its
runs' work made, each counted once, read for every routine at once (ESO-185: a family query for
each routine took 28 ms of every look at Routines on 12 routines, which the page makes each
second)."""

import sqlite3
from typing import Any, NamedTuple

from atlas.store import financial
from atlas.store.month_worth import Month

# Each routine's work: its runs' tasks, their helpers, and the follow-ups of each Atlas card the
# work made, each tagged with its routine; then the benefits of that work's cards and of the
# drafts its sessions made.
_BENEFITS = (
    "WITH RECURSIVE family(routine,id,session_id) AS ("
    "SELECT r.routine_id,t.id,t.session_id FROM tasks t JOIN routine_runs r ON r.task_id=t.id "
    "UNION SELECT f.routine,t.id,t.session_id FROM tasks t JOIN family f ON t.parent_id=f.id "
    "UNION SELECT f.routine,t.id,t.session_id FROM tasks t JOIN execution_followups e "
    "ON e.task_id=t.id JOIN family f ON e.execution_id=f.id) "
    "SELECT f.routine,c.outcome_id FROM family f JOIN financial_cards c "
    "ON c.kind='execution' AND c.card_id=f.id WHERE c.outcome_id IS NOT NULL "
    "UNION SELECT f.routine,c.outcome_id FROM family f JOIN approvals a "
    "ON a.session_id=f.session_id JOIN financial_cards c ON c.kind='approval' AND c.card_id=a.id "
    "WHERE c.outcome_id IS NOT NULL"
)


class RoutinesMoney(NamedTuple):
    """The month's money in play (`financial.in_play_goals`), and the benefits each routine's work
    found, by routine id; None holds any routine's."""

    goals: list[dict[str, Any]]
    benefits: dict[str | None, frozenset[str]]


def of_month(database: sqlite3.Connection, month: Month) -> RoutinesMoney:
    found: dict[str | None, set[str]] = {}
    for routine, outcome in database.execute(_BENEFITS):
        found.setdefault(routine, set()).add(outcome)
    every = frozenset(outcome for outcomes in found.values() for outcome in outcomes)
    return RoutinesMoney(
        financial.in_play_goals(database, month),
        {**{routine: frozenset(outcomes) for routine, outcomes in found.items()}, None: every},
    )


def figures(money: RoutinesMoney, routine_id: str | None) -> list[dict[str, Any]]:
    """Unresolved benefits a routine's work found, or any routine's (`routine_id` None), summed
    by book and currency, each benefit once, with their goals as the basis."""
    selected = money.benefits.get(routine_id, frozenset())
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    for entry in money.goals:
        if (
            entry["id"] not in selected
            or not entry["remaining_cents"]
            or entry["category"] == "answer"
        ):
            continue
        key = (entry["category"], entry["currency"])
        figure = grouped.setdefault(
            key,
            dict(
                book=key[0],
                currency=key[1],
                amount_cents=0,
                basis="",
                how="Unresolved finite financial benefits; each benefit counted once, from the same"
                " records as Home.",
            ),
        )
        figure["amount_cents"] += entry["remaining_cents"]
        figure["basis"] = ", ".join(filter(None, [figure["basis"], entry["goal"]]))
    return list(grouped.values())
