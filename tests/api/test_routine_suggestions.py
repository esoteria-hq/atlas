"""Routines Atlas suggests, on the engine: routine.suggestions reads them with what Atlas found in
the user's work (the Rolodex's pages, the calendar Atlas read); routine.suggestion_add saves one
as the user's routine, as any routine is saved (or switches the built-in it stands for back
on); dismiss hides one and restore brings it back."""

import re
import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from datetime import UTC, datetime

import pytest

from atlas import config
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.proactive.routine_block import schedule_words
from atlas.store import routine_suggestions
from atlas.store.connections import save_connection
from atlas.store.db import connect
from atlas.store.rolodex_pages import write
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_tavily import KEY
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


def instruction_of(suggestion_id: str) -> str:
    template = routine_suggestions.template(suggestion_id)
    assert template is not None
    return template.instruction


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
        "instruction": instruction_of("deals-gone-cold"),
        "schedule": "0 9 * * 1",
        # Friday 9 October at 3 pm UTC, the user's zone while they named none: Monday at 9 am.
        "next_at": datetime(2026, 10, 12, 9, 0, tzinfo=UTC).timestamp(),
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
        "week-ahead",
        "customer-check-ins",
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
    brief = offered(rpc)["brief-before-meetings"]
    # It switches Atlas's own brief on, whose words and timing aren't the suggestion's to say.
    assert (brief["turns_on"], brief["instruction"], brief["schedule"], brief["next_at"]) == (
        "brief:pre",
        None,
        None,
        None,
    )

    routine = rpc.call("routine.suggestion_add", {"suggestion_id": "brief-before-meetings"})[
        "routine"
    ]

    assert (routine["id"], routine["enabled"]) == ("brief:pre", True)
    assert rpc.call("brief.settings")["pre"] is True
    assert "brief-before-meetings" not in offered(rpc)


def test_brief_before_meetings_follows_which_meetings_get_a_brief_and_says_their_lead(
    rpc: Rpc,
) -> None:
    keep(person("Priya Shah", "priya@acme.com"))
    with maya() as database:
        on_the_calendar(database, "Acme weekly sync", NOW + 2 * DAY, "priya@acme.com")
        database.commit()
    rpc.call("brief.configure", {"pre_meetings": "external", "pre_lead": "15_minutes"})
    outside_only = offered(rpc)
    rpc.call("brief.configure", {"pre": False})
    off = offered(rpc)

    assert "brief-before-meetings" not in outside_only, "outside meetings still get their brief"
    assert off["brief-before-meetings"]["cadence"] == (
        "15 minutes before meetings with someone outside your company"
    ), "Add turns the briefs back on at the lead the user set"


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


@pytest.fixture
def a_competitor() -> None:
    """Maya called Fieldline a competitor, and its page knows its site."""
    write(
        [company("Fieldline", domains=["fieldline.com"], labels=["competitor"])],
        by="atlas",
        why="reading",
        users_word="Fieldline is a competitor.",
    )


@pytest.fixture
def web_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TAVILY_API_KEY", KEY)


@pytest.mark.usefixtures("a_competitor", "web_key")
def test_a_competitor_nothing_watches_is_offered_until_a_routine_watches_its_site(
    rpc: Rpc,
) -> None:
    brief = offered(rpc)["weekly-competitor-brief"]
    assert (brief["area"], brief["evidence"], brief["subjects"]) == (
        "marketing",
        "Fieldline is a competitor and nothing watches its site.",
        [{"name": "Fieldline", "page": "companies/fieldline.md"}],
    )

    rpc.call(
        "routine.save",
        {
            "name": "Pricing watch",
            "instruction": "Tell me what changed on the page.",
            "trigger": {
                "kind": "schedule",
                "cron": "0 9 * * *",
                "timezone": "UTC",
                "watches": [{"kind": "page", "url": "https://www.fieldline.com/pricing"}],
            },
        },
    )

    assert "weekly-competitor-brief" not in offered(rpc)


@pytest.mark.usefixtures("overdue")
def test_a_suggestion_first_runs_on_the_users_clock(rpc: Rpc) -> None:
    """Friday 9 October at 3 pm UTC is 8 am in Los Angeles, so a weekday 9 am routine first runs
    within the hour, not on Monday."""
    config.save_rep_timezone("America/Los_Angeles")

    overdue = offered(rpc)["overdue-tasks"]

    assert (overdue["schedule"], overdue["next_at"]) == (
        "0 9 * * 1-5",
        datetime(2026, 10, 9, 16, 0, tzinfo=UTC).timestamp(),
    )


FRIDAY_AT_4 = {"kind": "schedule", "cron": "0 16 * * 5"}
CHANGED = "List what is overdue, oldest first.\nThe list comes to me as this routine's result."


@pytest.mark.usefixtures("overdue")
@pytest.mark.parametrize(
    ("name", "saved_as"), [(None, "Overdue tasks"), ("Friday sweep", "Friday sweep")]
)
def test_an_add_with_changed_words_saves_them_in_the_suggestions_area(
    rpc: Rpc, name: str | None, saved_as: str
) -> None:
    """Change it first: the composer's words and when they run are saved, under the suggestion's
    name unless the user renamed it, and the routine still stands for the suggestion."""
    added = rpc.call(
        "routine.suggestion_add",
        {
            "suggestion_id": "overdue-tasks",
            "instruction": CHANGED,
            "trigger": FRIDAY_AT_4,
            **({"name": name} if name else {}),
        },
    )["routine"]

    assert added["area"] == "operations"
    routine = next(r for r in rpc.call("routine.list")["routines"] if r["id"] == added["id"])
    assert (
        routine["name"],
        routine["instruction"],
        routine["trigger"]["cron"],
        routine["area"],
        routine["next_at"],
    ) == (
        saved_as,
        CHANGED,
        "0 16 * * 5",
        "operations",
        datetime(2026, 10, 9, 16, 0, tzinfo=UTC).timestamp(),
    )
    assert "overdue-tasks" not in offered(rpc)


@pytest.mark.usefixtures("overdue")
def test_an_add_with_a_trigger_routine_save_refuses_saves_nothing(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as refused:
        rpc.call(
            "routine.suggestion_add",
            {
                "suggestion_id": "overdue-tasks",
                "trigger": {"kind": "schedule", "cron": "every friday"},
            },
        )

    assert refused.value.code == RpcErrorCode.INVALID_PARAMS
    assert rpc.call("routine.list")["routines"] == []
    assert "overdue-tasks" in offered(rpc)


def test_atlas_own_brief_takes_no_changed_words(rpc: Rpc) -> None:
    rpc.call("brief.configure", {"pre": False})
    keep(person("Priya Shah", "priya@acme.com"))
    with maya() as database:
        on_the_calendar(database, "Acme weekly sync", NOW + 2 * DAY, "priya@acme.com")
        database.commit()

    with pytest.raises(RpcError) as refused:
        rpc.call(
            "routine.suggestion_add",
            {"suggestion_id": "brief-before-meetings", "trigger": FRIDAY_AT_4},
        )

    assert refused.value.code == RpcErrorCode.INVALID_PARAMS
    assert "brief settings" in str(refused.value)
    assert rpc.call("brief.settings")["pre"] is False


def test_manager_one_on_one_prep_says_when_its_schedule_runs(rpc: Rpc) -> None:
    keep(person("Sam Lee", "sam@northwind.io", colleague=True))
    with maya() as database:
        on_the_calendar(
            database, "Maya / Sam", NOW + 2 * DAY, "maya@northwind.io", "sam@northwind.io"
        )
        database.commit()

    prep = offered(rpc)["manager-one-on-one-prep"]

    assert (prep["cadence"], prep["schedule"]) == ("every weekday at 7 am", "0 7 * * 1-5")
    assert prep["cadence"] == schedule_words(str(prep["schedule"]))
