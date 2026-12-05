"""Routines Atlas suggests: each of the fixed catalogue shows only while its evidence check finds
something in the user's work (the Rolodex's pages, the calendar Atlas read, their connections) and
no equivalent routine exists, saying what it found; a dismissed one stays away 30 days."""

import datetime
import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from atlas import config, paths
from atlas.store import meetings, open_items, routine_suggestions
from atlas.store.connections import save_connection
from atlas.store.routines import save as save_routine
from tests.store.rolodex_page_records import company, keep, person

DAY = 86_400.0
NOW = datetime.datetime(2026, 10, 9, 15, 0, tzinfo=datetime.UTC).timestamp()


def shown(database: sqlite3.Connection, now: float = NOW) -> dict[str, str]:
    return {s.template.id: s.evidence for s in routine_suggestions.suggestions(database, now=now)}


def days_ago(days: int) -> datetime.date:
    return datetime.date(2026, 10, 9) - datetime.timedelta(days=days)


def client(name: str, touched: int, **fields: Any) -> Any:
    """A client at Contoso last in touch `touched` days ago."""
    address = f"{name.split()[0].lower()}@contoso.com"
    return person(
        name,
        address,
        company="companies/contoso",
        relationship="client",
        last_touch=days_ago(touched),
        **fields,
    )


def deal(name: str, stage: str, *people: str) -> dict[str, Any]:
    return {"name": name, "stage": stage, "people": list(people)}


def on_the_calendar(database: sqlite3.Connection, title: str, at: float, *guests: str) -> None:
    """A meeting Atlas read off the user's calendar."""
    start = datetime.datetime.fromtimestamp(at, datetime.UTC)
    meetings.save_meeting(
        database,
        {
            "title": title,
            "start": start.isoformat(),
            "end": (start + datetime.timedelta(hours=1)).isoformat(),
            "attendees": list(guests),
            "all_day": False,
            "declined": False,
        },
        connection_id="google-1",
        calendar_id="primary",
        event_id=title,
    )


def test_nothing_is_suggested_from_an_empty_rolodex(database: sqlite3.Connection) -> None:
    assert shown(database) == {}


def test_deals_gone_cold_names_each_open_deal_whose_people_went_quiet(
    database: sqlite3.Connection,
) -> None:
    keep(
        client("Elena Ruiz", 14),
        client("Kai Moto", 3),
        company(
            "Contoso",
            deals=[
                deal("Contoso renewal", "replied", "people/elena-ruiz"),
                deal("Contoso pilot", "replied", "people/kai-moto"),
            ],
        ),
    )

    assert shown(database)["deals-gone-cold"] == (
        "Contoso renewal has gone quiet: you and Elena Ruiz were last in touch 14 days ago."
    )


def test_days_gone_quiet_count_to_the_users_own_day(database: sqlite3.Connection) -> None:
    config.save_rep_timezone("Etc/GMT+8")
    keep(
        client("Elena Ruiz", 14),
        company("Contoso", deals=[deal("Contoso renewal", "replied", "people/elena-ruiz")]),
    )

    evening = NOW + 12 * 3600

    assert shown(database, now=evening)["deals-gone-cold"] == (
        "Contoso renewal has gone quiet: you and Elena Ruiz were last in touch 14 days ago."
    )


def test_a_deal_with_anyone_on_it_still_in_touch_is_not_cold(
    database: sqlite3.Connection,
) -> None:
    keep(
        client("Elena Ruiz", 20),
        client("Kai Moto", 2),
        company(
            "Contoso",
            deals=[deal("Contoso renewal", "replied", "people/elena-ruiz", "people/kai-moto")],
        ),
    )

    assert "deals-gone-cold" not in shown(database)


def test_a_won_deal_never_goes_cold(database: sqlite3.Connection) -> None:
    keep(
        client("Elena Ruiz", 14),
        company("Contoso", deals=[deal("Contoso", "won", "people/elena-ruiz")]),
    )

    assert "deals-gone-cold" not in shown(database)


def test_replies_i_owe_counts_who_waits_on_the_user_and_what_the_user_promised(
    database: sqlite3.Connection,
) -> None:
    owed = {"who": "user", "what": "Send the pricing sheet", "source": "raw/2026/10/gm-1.md"}
    theirs = {"who": "them", "what": "Share the deck", "source": "raw/2026/10/gm-2.md"}
    keep(
        client("Elena Ruiz", 3, waiting_on_user=True),
        client("Kai Moto", 2, waiting_on_user=True),
        # Answered already; wrote only an hour ago; waiting too long to still count; a vendor.
        client("Uma Lind", 3, waiting_on_user=False),
        client("Sol Berg", 0, waiting_on_user=True),
        client("Ivo Penn", 20, waiting_on_user=True),
        person("Ada Vend", "ada@supply.com", relationship="vendor", last_touch=days_ago(3),
               waiting_on_user=True),
        client("Wes Hale", 3, owes=[owed, theirs]),
    )  # fmt: skip

    assert shown(database)["replies-i-owe"] == (
        "Elena Ruiz and Kai Moto are waiting on your reply, and 1 thing you promised is still open."
    )


def test_one_thing_owed_is_not_yet_a_routine(database: sqlite3.Connection) -> None:
    keep(client("Elena Ruiz", 3, waiting_on_user=True))

    assert "replies-i-owe" not in shown(database)


def test_briefs_before_meetings_is_suggested_only_while_pre_meeting_briefs_are_off(
    database: sqlite3.Connection,
) -> None:
    keep(
        person("Priya Shah", "priya@acme.com"),
        person("Sam Lee", "sam.lee.example@gmail.com", colleague=True),
    )
    save_connection(
        database, provider="google", address="maya@northwind.io", name="Maya", scopes=(), now=0
    )
    on_the_calendar(database, "Team standup", NOW + DAY, "maya@northwind.io", "ana@northwind.io")
    on_the_calendar(database, "Pipeline review", NOW + DAY, "sam.lee.example@gmail.com")
    on_the_calendar(database, "Acme weekly sync", NOW + 2 * DAY, "priya@acme.com")
    on_the_calendar(database, "Last week's call", NOW - 2 * DAY, "priya@acme.com")
    on_the_calendar(database, "Next month's call", NOW + 20 * DAY, "priya@acme.com")
    save_routine(
        database,
        routine_id="brief:pre",
        name="Pre-meeting brief",
        instruction="Brief",
        schedule=None,
        timezone="UTC",
        enabled=True,
        next_at=None,
        now=NOW,
    )
    assert "brief-before-meetings" not in shown(database)

    database.execute("UPDATE routines SET enabled=0 WHERE id='brief:pre'")

    assert shown(database)["brief-before-meetings"] == (
        "Pre-meeting briefs are off, and you have 1 meeting with people outside your company"
        " this week, the first with Priya Shah (Acme weekly sync)."
    )


def test_weekly_pipeline_read_needs_a_connected_crm_with_open_deals(
    database: sqlite3.Connection,
) -> None:
    keep(
        client("Elena Ruiz", 1),
        company(
            "Contoso",
            deals=[
                deal("Contoso renewal", "replied", "people/elena-ruiz"),
                deal("Contoso pilot", "lost", "people/elena-ruiz"),
            ],
        ),
    )
    assert "weekly-pipeline-read" not in shown(database)

    save_connection(
        database, provider="hubspot", address="maya@northwind.io", name="Maya", scopes=(), now=0
    )

    assert shown(database)["weekly-pipeline-read"] == (
        "HubSpot is connected and your Rolodex holds 1 open deal."
    )


def test_an_equivalent_routine_or_a_dismissal_hides_a_suggestion(
    database: sqlite3.Connection,
) -> None:
    keep(
        client("Elena Ruiz", 14),
        company("Contoso", deals=[deal("Contoso renewal", "replied", "people/elena-ruiz")]),
    )

    routine_suggestions.dismiss(database, "deals-gone-cold", now=NOW)
    assert "deals-gone-cold" not in shown(database)
    assert "deals-gone-cold" in shown(database, now=NOW + 31 * DAY)
    routine_suggestions.restore(database, "deals-gone-cold")
    assert "deals-gone-cold" in shown(database)

    save_routine(
        database,
        routine_id=None,
        name="deals gone cold",
        instruction="Mine",
        schedule="0 9 * * 1",
        timezone="UTC",
        enabled=False,
        next_at=NOW + DAY,
        now=NOW,
    )
    assert "deals-gone-cold" not in shown(database)


def test_overnight_prospecting_needs_customers_to_find_more_like_and_a_mailbox_for_the_drafts(
    database: sqlite3.Connection,
) -> None:
    keep(
        person("Elena Ruiz", "elena@fabrikam.com", relationship="prospect", last_touch=days_ago(3)),
        company("Supply Co", relationship="vendor"),
        company("Tailspin", deals=[deal("Tailspin pilot", "lost")]),
    )
    # Prospects alone, a vendor and a lost deal are no customers to find more like.
    assert "overnight-prospecting" not in shown(database)

    keep(
        company("Contoso", deals=[deal("Contoso renewal", "replied")]),
        company("Fabrikam", relationship="client"),
        company("Globex", relationship="client"),
    )
    assert shown(database)["overnight-prospecting"] == (
        "You have open deals or clients at Contoso, Fabrikam and 1 more, and Google is connected"
        " for the drafts."
    )

    database.execute("DELETE FROM connections")

    assert "overnight-prospecting" not in shown(database)


def test_account_news_watches_the_companies_with_open_deals_or_that_are_clients(
    database: sqlite3.Connection,
) -> None:
    keep(
        client("Elena Ruiz", 3),
        company("Contoso", deals=[deal("Contoso renewal", "replied", "people/elena-ruiz")]),
        company("Fabrikam", relationship="client"),
        company("Tailspin", deals=[deal("Tailspin pilot", "lost")]),
        company("Supply Co", relationship="vendor"),
    )

    assert shown(database)["account-news"] == (
        "You have open deals or clients at Contoso and Fabrikam."
    )


def test_account_news_is_not_suggested_without_an_account_the_user_sells_to(
    database: sqlite3.Connection,
) -> None:
    keep(company("Tailspin", deals=[deal("Tailspin pilot", "won")], relationship="vendor"))

    assert "account-news" not in shown(database)


def test_manager_one_on_one_prep_needs_a_meeting_with_one_colleague_this_week(
    database: sqlite3.Connection,
) -> None:
    keep(person("Sam Lee", "sam@northwind.io", colleague=True))
    # With people outside the company; with two colleagues; past; too far ahead.
    on_the_calendar(database, "Acme sync", NOW + DAY, "maya@northwind.io", "priya@acme.com")
    on_the_calendar(
        database, "Team standup", NOW + DAY, "maya@northwind.io", "sam@northwind.io",
        "ana@northwind.io",
    )  # fmt: skip
    on_the_calendar(database, "Last 1:1", NOW - 5 * DAY, "maya@northwind.io", "sam@northwind.io")
    on_the_calendar(database, "Later 1:1", NOW + 20 * DAY, "maya@northwind.io", "sam@northwind.io")
    assert "manager-one-on-one-prep" not in shown(database)

    on_the_calendar(database, "Maya / Sam", NOW + 2 * DAY, "maya@northwind.io", "sam@northwind.io")

    assert shown(database)["manager-one-on-one-prep"] == (
        "You have a one-on-one with Sam Lee from your company this week (Maya / Sam)."
    )


def test_companies_to_contact_counts_the_companies_the_user_sells_to_with_no_crm_needed(
    database: sqlite3.Connection,
) -> None:
    keep(
        company("Supply Co", relationship="vendor"),
        company("Initech", relationship="partner"),
        company("Umbrella", relationship="investor"),
    )
    # Vendors, partners and investors are no one to sell to.
    assert "companies-to-contact" not in shown(database)

    keep(
        company("Contoso", relationship="prospect"),
        company("Fabrikam", relationship="client"),
        # An open deal says the user sells there, with no word on the relationship.
        company("Globex", deals=[deal("Globex renewal", "negotiating")]),
    )

    assert shown(database)["companies-to-contact"] == (
        "You have open deals, clients or prospects at Contoso, Fabrikam and 1 more."
    )


def desktop_templates() -> dict[str, str]:
    """New routine's templates, each name to its sentence, as `routine-templates.ts` has them."""
    source = (
        Path(__file__).resolve().parents[2]
        / "desktop/src/renderer/app/routines/routine-templates.ts"
    ).read_text()
    literal = r'"(?:[^"\\]|\\.)*"'
    template = (
        rf"name: ({literal}),\s*description:\s*{literal},\s*sentence:\s*((?:{literal}\s*\+?\s*)+)"
    )
    return {
        json.loads(name): "".join(json.loads(part) for part in re.findall(literal, sentence))
        for name, sentence in re.findall(template, source)
    }


# The sales routines offered both as a template and as Atlas's suggestion: when the template's
# sentence says it runs, and the suggestion's schedule.
BOTH = {
    "Replies I owe": ("Every weekday at 8 am", "0 8 * * 1-5"),
    "Overnight prospecting": ("Every weekday at 3 am", "0 3 * * 1-5"),
    "Account news": ("Every Monday at 7 am", "0 7 * * 1"),
    "Manager 1:1 prep": ("Every weekday at 7 am", "0 7 * * 1-5"),
    "Companies to contact this week": ("Every Monday at 8 am", "0 8 * * 1"),
}


def test_a_template_and_its_suggestion_go_by_one_name_and_say_the_same_thing() -> None:
    """A picked template is saved under its name, which hides the suggestion of that name; the
    template's sentence is the suggestion's instruction with when it runs in front."""
    templates = desktop_templates()
    catalogue = {t.name: t for t in routine_suggestions.CATALOGUE}
    for name, (when, schedule) in BOTH.items():
        suggestion = catalogue[name]
        said = " ".join(suggestion.instruction.split())
        assert (name, suggestion.schedule) == (name, schedule)
        assert (name, templates.get(name)) == (name, f"{when}, {said[0].lower()}{said[1:]}")


def found(database: sqlite3.Connection, suggestion_id: str, now: float = NOW) -> Any:
    """The suggestion `suggestion_id` as the catalogue offers it now: its evidence, the pages it
    names and what is at stake."""
    offered = routine_suggestions.suggestions(database, now=now)
    return next(s for s in offered if s.template.id == suggestion_id)


def named(suggestion: Any) -> list[tuple[str, str]]:
    return [(subject.name, subject.page) for subject in suggestion.subjects]


def at_stake(suggestion: Any) -> tuple[str, int, str] | None:
    figure = suggestion.figure
    return None if figure is None else (figure.book, figure.amount_cents, figure.currency)


def priced(name: str, stage: str, amount: int, *people: str, **fields: Any) -> dict[str, Any]:
    return {**deal(name, stage, *people), "amount": amount, "currency": "USD", **fields}


def test_deals_gone_cold_names_the_quiet_people_and_the_largest_quiet_deal(
    database: sqlite3.Connection,
) -> None:
    keep(
        client("Elena Ruiz", 14),
        client("Kai Moto", 20),
        client("Uma Lind", 2),
        company(
            "Contoso",
            deals=[
                priced("Contoso pilot", "replied", 12_000, "people/elena-ruiz"),
                priced("Contoso rollout", "meeting", 40_000, "people/kai-moto"),
                priced("Contoso add-on", "replied", 90_000, "people/uma-lind"),
            ],
        ),
    )

    cold = found(database, "deals-gone-cold")

    assert named(cold) == [
        ("Kai Moto", "people/kai-moto.md"),
        ("Elena Ruiz", "people/elena-ruiz.md"),
    ]
    assert at_stake(cold) == ("grow", 4_000_000, "USD")


def test_a_quiet_deal_with_no_amount_names_its_people_and_no_money(
    database: sqlite3.Connection,
) -> None:
    keep(
        client("Elena Ruiz", 14),
        company("Contoso", deals=[deal("Contoso pilot", "replied", "people/elena-ruiz")]),
    )

    cold = found(database, "deals-gone-cold")

    assert (named(cold), at_stake(cold)) == ([("Elena Ruiz", "people/elena-ruiz.md")], None)


def test_replies_i_owe_names_who_waits_and_what_their_deal_is_worth(
    database: sqlite3.Connection,
) -> None:
    keep(
        client("Elena Ruiz", 3, waiting_on_user=True),
        client("Kai Moto", 2, waiting_on_user=True),
        company("Contoso", deals=[priced("Contoso renewal", "replied", 25_000, "people/kai-moto")]),
    )

    owed = found(database, "replies-i-owe")

    assert named(owed) == [
        ("Elena Ruiz", "people/elena-ruiz.md"),
        ("Kai Moto", "people/kai-moto.md"),
    ]
    assert at_stake(owed) == ("save", 2_500_000, "USD")


def test_brief_before_meetings_names_the_first_guest_and_their_deal(
    database: sqlite3.Connection,
) -> None:
    keep(
        person("Priya Shah", "priya@acme.com", company="companies/acme"),
        company("Acme", deals=[priced("Acme pilot", "meeting", 30_000, "people/priya-shah")]),
    )
    save_routine(
        database, routine_id="brief:pre", name="Pre-meeting brief", instruction="Brief",
        schedule=None, timezone="UTC", enabled=False, next_at=None, now=NOW,
    )  # fmt: skip
    on_the_calendar(database, "Acme weekly sync", NOW + 2 * DAY, "priya@acme.com")

    brief = found(database, "brief-before-meetings")

    assert named(brief) == [("Priya Shah", "people/priya-shah.md")]
    assert at_stake(brief) == ("grow", 3_000_000, "USD")


def test_a_colleagues_one_on_one_names_them_and_carries_no_money(
    database: sqlite3.Connection,
) -> None:
    keep(person("Sam Lee", "sam@northwind.io", colleague=True))
    on_the_calendar(database, "Maya / Sam", NOW + 2 * DAY, "maya@northwind.io", "sam@northwind.io")

    prep = found(database, "manager-one-on-one-prep")

    assert (named(prep), at_stake(prep)) == ([("Sam Lee", "people/sam-lee.md")], None)


def test_the_account_checks_name_the_companies_their_evidence_names(
    database: sqlite3.Connection,
) -> None:
    keep(
        company("Contoso", deals=[priced("Contoso renewal", "replied", 25_000)]),
        company("Fabrikam", relationship="client"),
        company("Globex", relationship="client"),
    )
    save_connection(
        database, provider="google", address="maya@northwind.io", name="Maya", scopes=(), now=0
    )

    companies = [("Contoso", "companies/contoso.md"), ("Fabrikam", "companies/fabrikam.md")]
    for each in ("account-news", "overnight-prospecting", "companies-to-contact"):
        offered = found(database, each)
        assert (each, named(offered), at_stake(offered)) == (each, companies, None)


def test_a_pipeline_read_names_no_one_and_no_money(database: sqlite3.Connection) -> None:
    keep(company("Contoso", deals=[priced("Contoso renewal", "replied", 25_000)]))
    save_connection(
        database, provider="hubspot", address="maya@northwind.io", name="Maya", scopes=(), now=0
    )

    pipeline = found(database, "weekly-pipeline-read")

    assert (named(pipeline), at_stake(pipeline)) == ([], None)


def closing_in(days: int) -> str:
    return (datetime.date(2026, 10, 9) + datetime.timedelta(days=days)).isoformat()


def test_renewals_closing_soon_names_the_save_deals_closing_within_sixty_days(
    database: sqlite3.Connection,
) -> None:
    keep(
        client("Elena Ruiz", 3),
        client("Kai Moto", 3),
        company(
            "Contoso",
            deals=[
                priced("Contoso renewal", "negotiating", 48_000, "people/elena-ruiz",
                       close=closing_in(24)),
                priced("Contoso expansion", "meeting", 20_000, "people/kai-moto",
                       close=closing_in(40)),
                # New business, a renewal too far off, one that closed already, and one with no
                # close date.
                priced("Contoso pilot", "meeting", 90_000, "people/kai-moto", close=closing_in(5)),
                priced("Contoso 2028 renewal", "replied", 70_000, close=closing_in(200)),
                priced("Contoso old renewal", "negotiating", 30_000, close=closing_in(-3)),
                priced("Contoso support renewal", "replied", 5_000),
            ],
        ),
    )  # fmt: skip

    renewals = found(database, "renewals-closing-soon")

    assert renewals.evidence == (
        "2 renewals close in the next 60 days: Contoso renewal in 24 days and Contoso expansion"
        " in 40 days."
    )
    assert named(renewals) == [
        ("Elena Ruiz", "people/elena-ruiz.md"),
        ("Kai Moto", "people/kai-moto.md"),
    ]
    assert at_stake(renewals) == ("save", 4_800_000, "USD")


def test_one_renewal_closing_soon_is_said_by_its_name_and_date(
    database: sqlite3.Connection,
) -> None:
    keep(
        client("Elena Ruiz", 3),
        company(
            "Contoso",
            deals=[priced("Contoso renewal", "negotiating", 48_000, "people/elena-ruiz",
                          close=closing_in(24))],
        ),
    )  # fmt: skip

    assert found(database, "renewals-closing-soon").evidence == (
        "Contoso renewal closes on 2 November, in 24 days."
    )


def test_a_renewal_closes_today_by_the_users_own_day(database: sqlite3.Connection) -> None:
    config.save_rep_timezone("America/Los_Angeles")
    evening = datetime.datetime(2026, 10, 9, 3, 0, tzinfo=datetime.UTC).timestamp()
    keep(
        company(
            "Contoso",
            deals=[priced("Contoso renewal", "negotiating", 48_000, close="2026-10-08")],
        ),
    )

    assert found(database, "renewals-closing-soon", now=evening).evidence == (
        "Contoso renewal closes today."
    )


def _routine(database: sqlite3.Connection, name: str, instruction: str = "Mine") -> str:
    return save_routine(
        database,
        routine_id=None,
        name=name,
        instruction=instruction,
        schedule="0 9 * * 1",
        timezone="UTC",
        enabled=True,
        next_at=NOW + DAY,
        now=NOW,
    ).id


def test_renewals_closing_soon_holds_only_while_one_closes_in_the_window(
    database: sqlite3.Connection,
) -> None:
    keep(
        company(
            "Contoso",
            deals=[
                priced("Contoso renewal", "negotiating", 48_000, close=closing_in(61)),
                priced("Contoso pilot", "meeting", 9_000, close=closing_in(3)),
            ],
        ),
    )
    assert "renewals-closing-soon" not in shown(database)

    keep(
        company(
            "Contoso",
            deals=[priced("Contoso renewal", "negotiating", 48_000, close=closing_in(60))],
        ),
    )
    assert "renewals-closing-soon" in shown(database)

    routine_suggestions.dismiss(database, "renewals-closing-soon", now=NOW)
    assert "renewals-closing-soon" not in shown(database)
    routine_suggestions.restore(database, "renewals-closing-soon")

    routine_suggestions.added(database, "renewals-closing-soon", _routine(database, "Mine"))
    assert "renewals-closing-soon" not in shown(database)


def test_a_connected_money_app_with_no_routine_reading_it_suggests_a_weekly_money_read(
    database: sqlite3.Connection,
) -> None:
    assert "weekly-money-read" not in shown(database)

    save_connection(
        database, provider="mercury", address="maya@northwind.io", name="Maya", scopes=(), now=0
    )

    money = found(database, "weekly-money-read")
    assert (money.evidence, named(money), at_stake(money)) == (
        "Mercury is connected, and none of your routines reads it.",
        [],
        None,
    )


def test_a_routine_of_the_users_that_reads_the_money_app_holds_the_money_read_back(
    database: sqlite3.Connection,
) -> None:
    save_connection(
        database, provider="mercury", address="maya@northwind.io", name="Maya", scopes=(), now=0
    )
    _routine(database, "Cash check", "Every morning, read my balance in Mercury.")

    assert "weekly-money-read" not in shown(database)


def test_a_routine_reads_a_money_app_only_by_its_whole_name(database: sqlite3.Connection) -> None:
    save_connection(
        database, provider="brex", address="maya@northwind.io", name="Maya", scopes=(), now=0
    )
    _routine(database, "Brexit watch", "Every Friday, list the news on Brexit_tariffs and 100%.")

    assert found(database, "weekly-money-read").evidence == (
        "Brex is connected, and none of your routines reads it."
    )


def test_a_routine_reads_a_money_app_only_by_its_name_as_spelled(
    database: sqlite3.Connection,
) -> None:
    paths.config_file().write_text("finance:\n  providers:\n    ramp: on\n")
    save_connection(
        database, provider="ramp", address="maya@northwind.io", name="Maya", scopes=(), now=0
    )
    _routine(database, "Hiring plan", "Every Monday, list how we ramp up the new SDRs.")

    assert found(database, "weekly-money-read").evidence == (
        "Ramp is connected, and none of your routines reads it."
    )


def test_every_connected_money_app_is_checked_for_a_routine_reading_it(
    database: sqlite3.Connection,
) -> None:
    for at, provider in enumerate(("mercury", "brex", "expensify")):
        save_connection(
            database, provider=provider, address="maya@northwind.io", name="M", scopes=(), now=at
        )
    _routine(database, "Cash check", "Every morning, read my balance in Mercury.")

    assert found(database, "weekly-money-read").evidence == (
        "Brex and Expensify are connected, and none of your routines reads them."
    )


def test_a_dismissed_or_added_money_read_stays_away(database: sqlite3.Connection) -> None:
    save_connection(
        database, provider="mercury", address="maya@northwind.io", name="Maya", scopes=(), now=0
    )
    routine_suggestions.dismiss(database, "weekly-money-read", now=NOW)
    assert "weekly-money-read" not in shown(database)

    routine_suggestions.restore(database, "weekly-money-read")
    _routine(database, "Weekly money read")
    assert "weekly-money-read" not in shown(database)


def late(database: sqlite3.Connection, text: str, days: float, **fields: Any) -> None:
    """An open item whose deadline passed `days` ago (is still ahead, when negative)."""
    item = open_items.add(
        database,
        {
            "goal_key": text,
            "text": text,
            "done_when": "It is done.",
            "waiting_on": "them",
            "check_at": NOW + DAY,
            "deadline": NOW - days * DAY,
        },
        evidence="Said so.",
        task_id="chat",
        now=NOW - 30 * DAY,
    )
    if fields:
        database.execute(
            f"UPDATE open_items SET {', '.join(f'{name} = ?' for name in fields)} WHERE id = ?",
            (*fields.values(), item.id),
        )


def test_overdue_tasks_name_the_most_overdue_open_items_once_three_are_late(
    database: sqlite3.Connection,
) -> None:
    late(database, "Acme owes the signed PO for their pilot.", 6)
    late(database, "Send Globex the revised SOW.", 1, waiting_on="user")
    late(database, "Initech owes the security review.", 3)
    late(database, "Umbrella owes the W-9.", 0.25)
    late(database, "Hooli's contract is due back.", -2)

    overdue = found(database, "overdue-tasks")
    assert (overdue.evidence, named(overdue), at_stake(overdue)) == (
        "4 things Atlas is keeping track of are past their deadline: Acme owes the signed PO for"
        " their pilot (6 days late), Initech owes the security review (3 days late) and 2 more.",
        [],
        None,
    )


def test_two_overdue_items_are_a_to_do_not_a_routine(database: sqlite3.Connection) -> None:
    late(database, "Acme owes the signed PO for their pilot.", 6)
    late(database, "Initech owes the security review.", 3)
    late(database, "Hooli's contract is due back.", -2)

    assert "overdue-tasks" not in shown(database)


def test_an_item_done_or_whose_tracking_the_user_stopped_is_not_overdue(
    database: sqlite3.Connection,
) -> None:
    late(database, "Acme owes the signed PO for their pilot.", 6)
    late(database, "Initech owes the security review.", 3)
    late(database, "Umbrella owes the W-9.", 2, monitoring="stopped")
    late(database, "Globex owes the invoice.", 2, status="fulfilled", monitoring="stopped")

    assert "overdue-tasks" not in shown(database)


def test_each_suggestion_says_its_area_and_one_area_lists_only_its_own(
    database: sqlite3.Connection,
) -> None:
    late(database, "Acme owes the signed PO for their pilot.", 6)
    late(database, "Initech owes the security review.", 3)
    late(database, "Umbrella owes the W-9.", 2)
    save_connection(
        database, provider="mercury", address="maya@northwind.io", name="Maya", scopes=(), now=0
    )

    every = routine_suggestions.suggestions(database, now=NOW)
    operations = routine_suggestions.suggestions(database, now=NOW, area="operations")

    assert {s.template.id: s.template.area for s in every} == {
        "weekly-money-read": "finance",
        "overdue-tasks": "operations",
    }
    assert [s.template.id for s in operations] == ["overdue-tasks"]
    assert routine_suggestions.suggestions(database, now=NOW, area="marketing") == []


def test_every_template_belongs_to_one_area_of_the_business() -> None:
    assert {t.id: t.area for t in routine_suggestions.CATALOGUE} == {
        "deals-gone-cold": "sales",
        "replies-i-owe": "sales",
        "brief-before-meetings": "operations",
        "weekly-pipeline-read": "sales",
        "overnight-prospecting": "sales",
        "account-news": "sales",
        "manager-one-on-one-prep": "operations",
        "companies-to-contact": "sales",
        "renewals-closing-soon": "finance",
        "weekly-money-read": "finance",
        "weekly-competitor-brief": "marketing",
        "overdue-tasks": "operations",
    }
