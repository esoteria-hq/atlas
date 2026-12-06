"""The money line and Routines' worth on a profile of many shown money findings: a finding's
money or words changing names both pages within a look or two, and nothing changing names
nothing, however many times their words were said before (ESO-185: looking at them every second
on 379 findings kept a core busy)."""

from contextlib import closing

import pytest

from atlas.store import chat_areas
from atlas.store.db import connect, transaction
from tests.api.document_records import routine, run_of
from tests.api.money_findings import assessment, money_findings
from tests.api.page_change_cases import app_options as app_options
from tests.api.page_change_cases import pages_told, settled
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.waits import quiet_for, until

FINDINGS = 30


@pytest.fixture
def findings(clock: MovableClock) -> list[str]:
    """The shown findings' benefits, two in three found by a routine's runs."""
    renewals = routine("Renewals", clock.now)
    runs = [run_of(renewals, clock.now).id for _ in range(FINDINGS)]
    with closing(connect()) as database:
        return money_findings(database, now=clock.now.timestamp(), count=FINDINGS, runs=runs)


def both_named(rpc: Rpc) -> bool:
    """Whether pages.changed has named both money and routines since last asked, waiting."""
    named: set[str] = set()

    def both() -> bool:
        named.update(pages_told(rpc)())
        return {"money", "routines"} <= named

    return bool(until(both))


def test_nothing_changed_names_neither_page(rpc: Rpc, findings: list[str]) -> None:
    rpc.event()
    settled(rpc)

    assert quiet_for(2.5, pages_told(rpc))


def test_a_findings_money_changing_names_money_and_routines(rpc: Rpc, findings: list[str]) -> None:
    rpc.event()
    settled(rpc)

    with closing(connect()) as database, transaction(database):
        database.execute(
            "UPDATE financial_outcomes SET aggregate_cents=aggregate_cents+100000 WHERE id=?",
            (findings[1],),
        )

    assert both_named(rpc)


def test_atlas_placing_a_chat_whose_money_is_counted_names_money(
    rpc: Rpc, findings: list[str]
) -> None:
    assert rpc.call("financial.summary", {"area": "sales"})["in_play"] == []
    rpc.event()
    settled(rpc)

    with closing(connect()) as database:
        [session] = database.execute(
            "SELECT t.session_id FROM financial_cards f JOIN tasks t"
            " ON f.card_key = 'execution:' || t.id WHERE f.outcome_id = ?",
            (findings[1],),
        ).fetchone()
        chat_areas.place(database, session, "sales")

    assert rpc.call("financial.summary", {"area": "sales"})["in_play"] != []
    assert until(lambda: "money" in pages_told(rpc)()), "the area's money moved unannounced"


def test_a_findings_goal_reworded_names_money_and_routines(rpc: Rpc, findings: list[str]) -> None:
    rpc.event()
    settled(rpc)

    reworded = assessment(1, goal="Renew the user's Globex deal for two years at 6,000 USD")
    with closing(connect()) as database, transaction(database):
        database.execute(
            "UPDATE financial_outcomes SET assessment=? WHERE id=?",
            (reworded.model_dump_json(), findings[1]),
        )

    assert both_named(rpc)
    goals = [o["explanation"]["goal"] for o in rpc.call("financial.summary")["outcomes"]]
    assert "Renew your Globex deal for two years at $6,000" in goals
    grown = next(f for f in rpc.call("routine.list")["routines"][0]["worth"] if f["book"] == "grow")
    assert "Renew your Globex deal for two years at $6,000" in grown["basis"]


def test_a_routines_worth_adds_what_its_findings_still_have_in_play(
    rpc: Rpc, findings: list[str]
) -> None:
    # Two in three findings are the routine's; a third of all had half their money secured. Each
    # book's goals are said in its benefits' order (outcome-0, outcome-12, ...).
    routine_found = [n for n in range(FINDINGS) if n % 3 != 2]
    dollars = {n: (n % 40 + 5) * 1_000 for n in routine_found}
    in_play = sum(
        (dollars[n] - 50) * 100 - ((dollars[n] - 50) * 100 // 2 if n % 3 == 0 else 0)
        for n in routine_found
    )

    listed = rpc.call("routine.list")
    figures = listed["routines"][0]["worth"]

    assert sorted((f["book"], f["currency"]) for f in figures) == [("grow", "USD"), ("save", "USD")]
    assert sum(f["amount_cents"] for f in figures) == in_play
    saved = next(f for f in figures if f["book"] == "save")
    assert saved["basis"].split(", ")[:2] == [
        "Renew your Acme deal at $5,000",
        "Renew your Acme deal at $17,000",
    ]
    assert sum(f["amount_cents"] for f in listed["worth"]) == in_play
