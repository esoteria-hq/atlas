"""Routines Atlas suggests, on the engine: routine.suggestions reads them with what Atlas found in
the user's work (the Rolodex's pages, the calendar Atlas read); routine.suggestion_add saves one
as the user's routine, as any routine is saved (or switches the built-in it stands for back
on); dismiss hides one and restore brings it back."""

import re
import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from datetime import timedelta

import pytest

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.store.connections import save_connection
from atlas.store.db import connect
from atlas.store.rolodex_pages import write
from tests.api.atlas_card_results import settled
from tests.api.rpc import Rpc, RpcError
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_tavily import KEY, FakeTavily
from tests.store.rolodex_page_records import company, keep, person
from tests.store.test_routine_suggestions import NOW, days_ago, on_the_calendar
from tests.store.test_routine_suggestions_tracked import late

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
        "area": "sales",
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
        "weekly-competitor-brief",
        "overdue-tasks",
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


@pytest.fixture
def overdue() -> None:
    """Three things Atlas keeps track of for Maya are past their deadline."""
    with maya() as database:
        for days, text in enumerate(("Acme owes the PO.", "Initech owes the review.", "Pay Hooli")):
            late(database, text, days + 1)
        database.commit()


@pytest.mark.usefixtures("gone_cold", "overdue")
def test_each_suggestion_says_its_area_and_asked_for_one_area_only_its_own_come(
    rpc: Rpc,
) -> None:
    every = offered(rpc)
    operations = rpc.call("routine.suggestions", {"area": "operations"})["suggestions"]

    assert (every["deals-gone-cold"]["area"], every["overdue-tasks"]["area"]) == (
        "sales",
        "operations",
    )
    assert [s["id"] for s in operations] == ["overdue-tasks"]
    assert rpc.call("routine.suggestions", {"area": "marketing"})["suggestions"] == []


def test_an_area_not_of_the_business_is_refused(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as refused:
        rpc.call("routine.suggestions", {"area": "legal"})

    assert refused.value.code == RpcErrorCode.INVALID_PARAMS


@pytest.mark.usefixtures("overdue")
def test_a_routine_added_from_a_suggestion_takes_the_suggestions_area(rpc: Rpc) -> None:
    added = rpc.call("routine.suggestion_add", {"suggestion_id": "overdue-tasks"})["routine"]

    routine = next(r for r in rpc.call("routine.list")["routines"] if r["id"] == added["id"])
    assert (routine["name"], routine["area"]) == ("Overdue tasks", "operations")


FIELDLINE_PRICING = "https://www.fieldline.com/pricing"


class PageWatch:
    """A routine of Maya's that watches the page at `url`: each `reads` runs it once with the
    page reading `text`, and a run that finds it changed tells her so."""

    def __init__(self, rpc: Rpc, fake_openai: FakeOpenAI, fake_tavily: FakeTavily, url: str):
        self.rpc, self.fake_openai, self.fake_tavily, self.url = rpc, fake_openai, fake_tavily, url
        self.routine_id = rpc.call(
            "routine.save",
            {
                "name": "Pricing watch",
                "instruction": "Tell me what changed on the page.",
                "trigger": {
                    "kind": "schedule",
                    "cron": "0 9 * * *",
                    "timezone": "UTC",
                    "watches": [{"kind": "page", "url": url}],
                },
            },
        )["routine"]["id"]
        self.read: str | None = None

    def reads(self, text: str) -> None:
        self.fake_tavily.page(self.url, text)
        if self.read is not None and text != self.read:
            self.fake_openai.reply("The page changed.")
        self.read = text
        run = self.rpc.call("routine.run", {"routine_id": self.routine_id})
        assert settled(self.rpc, run["task_id"])["task"]["status"] == "completed"


def called_a_competitor(name: str, domain: str) -> None:
    """Maya called `name` a competitor, and the Rolodex keeps her word as its page's label."""
    write(
        [company(name, domains=[domain], labels=["competitor"])],
        by="atlas",
        why="reading",
        users_word=f"{name} is a competitor.",
    )


@pytest.fixture
def web_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TAVILY_API_KEY", KEY)


@pytest.mark.usefixtures("web_key")
def test_a_competitors_watched_page_that_changed_suggests_a_weekly_competitor_brief(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_tavily: FakeTavily, clock: MovableClock
) -> None:
    called_a_competitor("Fieldline", "fieldline.com")
    pricing = PageWatch(rpc, fake_openai, fake_tavily, "https://www.fieldline.com/pricing")
    pricing.reads("Team $40 a seat.")
    clock.now += timedelta(days=1)
    pricing.reads("Team $40 a seat.")
    assert "weekly-competitor-brief" not in offered(rpc)

    clock.now += timedelta(days=1)
    pricing.reads("Team $55 a seat.")
    clock.now += timedelta(days=1)
    pricing.reads("Team $55 a seat.")
    clock.now += timedelta(days=1)

    brief = offered(rpc)["weekly-competitor-brief"]
    assert (brief["area"], brief["evidence"], brief["subjects"], brief["figure"]) == (
        "marketing",
        "Fieldline's page fieldline.com/pricing changed 2 days ago.",
        [{"name": "Fieldline", "page": "companies/fieldline.md"}],
        None,
    )

    clock.now += timedelta(days=6)
    assert "weekly-competitor-brief" not in offered(rpc)


@pytest.mark.usefixtures("web_key")
def test_a_changed_page_of_a_company_not_called_a_competitor_suggests_nothing(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_tavily: FakeTavily
) -> None:
    keep(company("Fieldline", domains=["fieldline.com"], relationship="vendor"))
    called_a_competitor("Acme", "acme.com")
    pricing = PageWatch(rpc, fake_openai, fake_tavily, "https://www.fieldline.com/pricing")

    pricing.reads("Team $40 a seat.")
    pricing.reads("Team $55 a seat.")

    assert "weekly-competitor-brief" not in offered(rpc)
