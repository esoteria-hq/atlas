"""The month's money reads in time that grows with the findings shown, not their square: the money
line and Routines read it every second while the app is open (ESO-185: 379 findings kept a core
busy, each benefit looking through every card for its own, and each research step's page looked
for under every research session)."""

import sqlite3
from contextlib import closing
from datetime import UTC

import pytest

from atlas.harness.agent import utc_now
from atlas.store import financial, financial_accounting
from atlas.store.db import connect
from atlas.store.month_worth import month_of
from tests.api.document_records import routine, run_of
from tests.api.money_findings import money_findings


def _steps(database: sqlite3.Connection) -> int:
    """How much SQLite's machine ran to read the month's money, in thousands of its steps."""
    steps = 0

    def counted() -> int:
        nonlocal steps
        steps += 1
        return 0

    month = month_of(None, now=utc_now().timestamp(), zone=UTC)
    database.set_progress_handler(counted, 1_000)
    try:
        financial.summary(database, month)
        financial.in_play_goals(database, month)
    finally:
        database.set_progress_handler(None, 0)
    return steps


def _findings(database: sqlite3.Connection, first: int, count: int) -> None:
    now = utc_now()
    renewals = routine(f"Renewals {first}", now)
    runs = [run_of(renewals, now).id for _ in range(count)]
    money_findings(database, now=now.timestamp(), count=count, runs=runs, first=first)


def test_the_months_money_works_out_what_is_in_play_once(monkeypatch: pytest.MonkeyPatch) -> None:
    worked_out = [0]
    real = financial_accounting.in_play

    def counting(database: sqlite3.Connection) -> dict[str, financial_accounting.InPlay]:
        worked_out[0] += 1
        return real(database)

    with closing(connect()) as database:
        _findings(database, 0, 3)
        monkeypatch.setattr(financial_accounting, "in_play", counting)

        summary = financial.summary(database, month_of(None, now=utc_now().timestamp(), zone=UTC))

    assert summary["in_play"] and worked_out[0] == 1


def test_the_months_money_reads_in_time_that_grows_with_the_findings_not_their_square() -> None:
    with closing(connect()) as database:
        _findings(database, 0, 100)
        before = _steps(database)
        _findings(database, 100, 200)

        # Three times the findings: about three times the work (main's took 8.4 times).
        assert _steps(database) < 5 * before
