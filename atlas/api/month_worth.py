"""Legacy sent-card tally and answer count; canonical routine potential uses financial benefits."""

from __future__ import annotations

import sqlite3
from dataclasses import asdict
from datetime import UTC
from typing import TYPE_CHECKING

from atlas import config
from atlas.api.contracts.worth import MonthFigure, WorthTallyParams, WorthTallyResult
from atlas.api.method_answers import rpc
from atlas.store import month_worth, routine_money

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


def this_month(label: str | None, now: float) -> month_worth.Month:
    """The user's month `label` names ("2026-10"), or the one under way at `now`."""
    return month_worth.month_of(label, now=now, zone=config.rep_timezone() or UTC)


def month_benefits(database: sqlite3.Connection, now: float) -> routine_money.RoutinesMoney:
    """The month's money in play and every routine's benefits, worked out once, for a reader that
    shows many routines' worth."""
    return routine_money.of_month(database, this_month(None, now))


def routine_worth(
    database: sqlite3.Connection,
    routine_id: str,
    now: float,
    benefits: routine_money.RoutinesMoney | None = None,
) -> list[MonthFigure]:
    """Unresolved finite canonical benefits supported by this routine, counted once."""
    money = benefits or month_benefits(database, now)
    return [MonthFigure(**f) for f in routine_money.figures(money, routine_id)]


def routines_worth(
    database: sqlite3.Connection, now: float, benefits: routine_money.RoutinesMoney | None = None
) -> list[MonthFigure]:
    """Unresolved finite canonical benefits supported by any routine, counted once."""
    money = benefits or month_benefits(database, now)
    return [MonthFigure(**f) for f in routine_money.figures(money, None)]


async def tally(connection: RpcConnection, params: WorthTallyParams) -> WorthTallyResult:
    month = this_month(params.month, connection.accounts.clock().timestamp())
    return tally_of(connection.database, month)


def tally_of(database: sqlite3.Connection, month: month_worth.Month) -> WorthTallyResult:
    return WorthTallyResult(
        month=month.label,
        figures=_wire(month_worth.went_out(database, month)),
        answers=month_worth.answers(database, month),
    )


def _wire(figures: list[month_worth.Figure]) -> list[MonthFigure]:
    return [MonthFigure(**asdict(figure)) for figure in figures]


WORTH_ANSWERS = (
    rpc(
        "worth.tally",
        tally,
        (
            "What the cards that went out in the user's month are worth, in Grow and Save and"
            " each currency on its own, each deal once; and how many times Atlas answered the"
            " user."
        ),
    ),
)
