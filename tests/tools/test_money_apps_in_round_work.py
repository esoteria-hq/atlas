"""The action decision refuses the user's money apps in a Round's work, its Subagents' included:
any tool that declares it works through a finance account, whatever its handler does, and the
cloud computer's browser opening a money app's site. The Round isn't offered a money tool at all
(docs/adr/2026-11-18-the-round-never-reads-money-apps.md)."""

import json
import sqlite3
from collections.abc import Iterator
from dataclasses import replace

import pytest

from atlas.app_sites import APP_SITES
from atlas.config import FINANCE_SWITCHES
from atlas.tools.action_decision.decision import Refused
from atlas.tools.declarations import Account, needs_of, register, unregister
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.toolsets import TOOLSETS
from atlas.tools.unasked_money import REFUSED
from tests.fakes.scripted_reviewer import ScriptedReviewer, allow
from tests.tools.test_before_a_call import (
    _context,  # pyright: ignore[reportPrivateUsage] - the same run the decision's own tests build
    _decide,  # pyright: ignore[reportPrivateUsage] - the same call the decision's own tests make
)
from tests.tools.test_before_a_call import database as database

# A money tool added later, which reads its app without ever calling `finance.connected`.
LEDGER = "ReadLedgerForTest"
BREX_DASHBOARD = "https://dashboard.brex.com/card-transactions"


def _ledger(_args: JsonObject, _context: ToolContext) -> str:
    return json.dumps({"balance": "$12,400"})


@pytest.fixture(autouse=True)
def a_new_money_tool() -> Iterator[None]:
    register(
        LEDGER,
        {"description": "", "parameters": {"type": "object"}},
        _ledger,
        needs=Account("finance"),
        namespace="finance",
        step=("read", "a test ledger"),
        row=("Read the ledger", "reads"),
    )
    yield
    unregister(LEDGER)


@pytest.mark.parametrize("parent", [None, "round"])
def test_a_money_tool_is_refused_in_a_rounds_work_whatever_its_handler_does(
    database: sqlite3.Connection, parent: str | None
) -> None:
    context = (
        _context(database, trigger="round") if parent is None else _context(database, parent=parent)
    )

    decision = _decide(LEDGER, {}, context)

    assert isinstance(decision, Refused)
    assert decision.reason == REFUSED


def test_a_card_the_user_decided_still_reaches_its_money_app_in_a_rounds_work(
    database: sqlite3.Connection,
) -> None:
    context = replace(_context(database, trigger="round"), reviewed_card_id="card-1")

    decision = _decide(LEDGER, {}, context)

    assert not (isinstance(decision, Refused) and decision.reason == REFUSED)


def test_the_same_money_tool_isnt_refused_in_the_users_chat(database: sqlite3.Connection) -> None:
    decision = _decide(LEDGER, {}, _context(database, ScriptedReviewer(otherwise=allow())))

    assert not (isinstance(decision, Refused) and decision.reason == REFUSED)


@pytest.mark.parametrize("parent", [None, "round"])
def test_a_rounds_browser_never_opens_a_money_apps_site(
    database: sqlite3.Connection, parent: str | None
) -> None:
    reviewer = ScriptedReviewer(otherwise=allow())
    context = (
        _context(database, reviewer, trigger="round")
        if parent is None
        else _context(database, reviewer, parent=parent)
    )

    decision = _decide("OpenUrl", {"url": BREX_DASHBOARD}, context)

    assert isinstance(decision, Refused)
    assert decision.reason == REFUSED
    assert reviewer.asked == []


def test_every_money_app_has_its_site_so_a_rounds_browser_never_opens_one() -> None:
    assert set(FINANCE_SWITCHES) - set(APP_SITES) == set()


def test_a_round_still_opens_any_other_site(database: sqlite3.Connection) -> None:
    reviewer = ScriptedReviewer(otherwise=allow())
    context = _context(database, reviewer, trigger="round")

    decision = _decide("OpenUrl", {"url": "https://www.acme.com/pricing"}, context)

    assert not (isinstance(decision, Refused) and decision.reason == REFUSED)


def test_the_round_is_offered_no_money_tool() -> None:
    money = {
        name
        for name in TOOLSETS["round"]
        if isinstance(needs := needs_of(name), Account) and needs.kind == "finance"
    }

    assert money == set()
    assert "brex" in FINANCE_SWITCHES
