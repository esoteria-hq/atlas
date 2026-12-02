"""Routines Atlas suggests, on the engine: routine.suggestions reads them with what Atlas found in
the user's work (the Rolodex's pages, the calendar Atlas read); routine.suggestion_add saves one
as the user's routine, as any routine is saved (or switches the built-in it stands for back
on); dismiss hides one and restore brings it back."""

import re
import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager

import pytest

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.store.connections import save_connection
from atlas.store.db import connect
from tests.api.rpc import Rpc, RpcError
from tests.store.rolodex_page_records import company, keep, person
from tests.store.test_routine_suggestions import NOW, days_ago, on_the_calendar

DAY = 86_400.0


@contextmanager
def maya() -> Generator[sqlite3.Connection]:
    """The profile's database, with Maya's Gmail connected: she is the rep."""
    with closing(connect()) as database:
        save_connection(
            database, provider="google", address="maya@northwind.io", name="Maya", scopes=(), now=0
        )
        yield database


@pytest.fixture
def gone_cold() -> None:
    """Elena, a client on the open Contoso renewal, has been quiet 14 days."""
    keep(
        person(
            "Elena Ruiz",
            "elena@contoso.com",
            company="companies/contoso",
            relationship="client",
            last_touch=days_ago(14),
        ),
        company(
            "Contoso",
            deals=[
                {
                    "name": "Contoso renewal",
                    "stage": "replied",
                    "people": ["people/elena-ruiz"],
                    "amount": 48_000,
                    "currency": "USD",
                }
            ],
        ),
    )


def offered(rpc: Rpc) -> dict[str, dict[str, object]]:
    return {s["id"]: s for s in rpc.call("routine.suggestions")["suggestions"]}


@pytest.mark.usefixtures("gone_cold")
def test_add_saves_the_suggestion_as_the_reps_routine_and_it_is_no_longer_offered(
    rpc: Rpc,
) -> None:
    assert offered(rpc)["deals-gone-cold"] == {
        "id": "deals-gone-cold",
        "name": "Deals gone cold",
        "what": "finds the open deals whose people went quiet and drafts a check-in for each",
        "cadence": "every Monday at 9 am",
        "evidence": (
            "Contoso renewal has gone quiet: you and Elena Ruiz were last in touch 14 days ago."
        ),
        "turns_on": None,
        "subjects": [{"name": "Elena Ruiz", "page": "people/elena-ruiz.md"}],
        "figure": {"book": "save", "amount_cents": 4_800_000, "currency": "USD"},
    }

    routine = rpc.call("routine.suggestion_add", {"suggestion_id": "deals-gone-cold"})["routine"]

    assert (
        routine["name"],
        routine["trigger"]["cron"],
        routine["enabled"],
        routine["trigger"]["timezone"] is None,
    ) == (
        "Deals gone cold",
        "0 9 * * 1",
        True,
        True,
    )
    assert routine["id"] in {r["id"] for r in rpc.call("routine.list")["routines"]}
    assert "deals-gone-cold" not in offered(rpc)
    # The money goes first: biggest deal first, each amount shown as potential Grow.
    assert "Order them by the deal's amount in the Rolodex" in routine["instruction"]
    assert "potential Grow" in routine["instruction"]
    assert "starting with the biggest" in routine["instruction"]


@pytest.mark.parametrize(
    "suggestion_id",
    [
        "deals-gone-cold",
        "replies-i-owe",
        "weekly-pipeline-read",
        "overnight-prospecting",
        "account-news",
        "manager-one-on-one-prep",
        "companies-to-contact",
        "renewals-closing-soon",
        "weekly-money-read",
    ],
)
def test_add_saves_four_fields_whose_instruction_ends_with_who_gets_it_and_nothing_new(
    rpc: Rpc, suggestion_id: str
) -> None:
    """Each suggestion's routine is written by the writing-routines recipe: the goal with no tool
    named, then who gets the result and where, then what happens when nothing is new."""
    added = rpc.call("routine.suggestion_add", {"suggestion_id": suggestion_id})["routine"]

    routine = next(r for r in rpc.call("routine.list")["routines"] if r["id"] == added["id"])
    assert (routine["trigger"]["kind"], routine["ends_at"]) == ("schedule", None)
    *_, delivered, nothing_new = re.split(r"(?<=\.)\s+", routine["instruction"])
    assert "to me as this routine's result" in delivered
    assert re.fullmatch(
        r"When .+, (finish quietly without telling me|send me one line saying so)\.", nothing_new
    )
    assert not re.search(r"\b[a-z]+_[a-z_]+\b", routine["instruction"])


@pytest.mark.usefixtures("gone_cold")
def test_a_deleted_added_routine_brings_its_suggestion_back(rpc: Rpc) -> None:
    routine = rpc.call("routine.suggestion_add", {"suggestion_id": "deals-gone-cold"})["routine"]
    rpc.call("routine.delete", {"routine_id": routine["id"]})

    assert "deals-gone-cold" in offered(rpc)


@pytest.mark.usefixtures("gone_cold")
def test_dismiss_hides_a_suggestion_and_restore_brings_it_back(rpc: Rpc) -> None:
    assert rpc.call("routine.suggestion_dismiss", {"suggestion_id": "deals-gone-cold"})["accepted"]
    assert "deals-gone-cold" not in offered(rpc)

    assert rpc.call("routine.suggestion_restore", {"suggestion_id": "deals-gone-cold"})["accepted"]
    assert "deals-gone-cold" in offered(rpc)


def test_adding_brief_before_meetings_switches_pre_meeting_briefs_back_on(rpc: Rpc) -> None:
    rpc.call("brief.configure", {"pre": False})
    keep(person("Priya Shah", "priya@acme.com"))
    with maya() as database:
        on_the_calendar(database, "Acme weekly sync", NOW + 2 * DAY, "priya@acme.com")
        database.commit()
    assert offered(rpc)["brief-before-meetings"]["turns_on"] == "brief:pre"

    routine = rpc.call("routine.suggestion_add", {"suggestion_id": "brief-before-meetings"})[
        "routine"
    ]

    assert (routine["id"], routine["enabled"]) == ("brief:pre", True)
    assert rpc.call("brief.settings")["pre"] is True
    assert "brief-before-meetings" not in offered(rpc)


def test_an_unknown_suggestion_is_refused(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as refused:
        rpc.call("routine.suggestion_add", {"suggestion_id": "not-in-the-catalogue"})

    assert refused.value.code == RpcErrorCode.INVALID_PARAMS


def test_a_suggestion_with_no_one_and_no_money_sends_neither(rpc: Rpc) -> None:
    with maya() as database:
        save_connection(
            database, provider="mercury", address="maya@northwind.io", name="Maya", scopes=(), now=0
        )
        database.commit()

    money = offered(rpc)["weekly-money-read"]

    assert (money["evidence"], money["subjects"], money["figure"]) == (
        "Mercury is connected, and none of your routines reads it.",
        [],
        None,
    )
