"""Suggestions a first week can earn: Customer check-ins for clients gone quiet a month, and a
profile with only mail and a calendar, a few days in, offered Replies I owe and Week ahead."""

import sqlite3

from tests.store.rolodex_page_records import company, keep, person
from tests.store.test_routine_suggestions import (
    DAY,
    NOW,
    at_stake,
    client,
    found,
    named,
    on_the_calendar,
    priced,
    shown,
)
from tests.store.test_routine_suggestions_calendar import maya


def test_customer_check_ins_names_the_clients_quiet_a_month_and_their_deal(
    database: sqlite3.Connection,
) -> None:
    keep(
        client("Elena Ruiz", 35),
        client("Kai Moto", 41),
        client("Uma Lind", 30),
        client("Sol Berg", 10),
        person(
            "Ravi Prospect", "ravi@globex.com", relationship="prospect", last_touch="2026-08-01"
        ),
        company("Contoso", deals=[priced("Contoso renewal", "replied", 25_000, "people/kai-moto")]),
    )

    assert shown(database)["customer-check-ins"] == (
        "3 clients haven't heard from you in 30 days or more: Kai Moto at Contoso (41 days),"
        " Elena Ruiz at Contoso (35 days) and 1 more."
    )
    check_ins = found(database, "customer-check-ins")
    assert named(check_ins) == [
        ("Kai Moto", "people/kai-moto.md"),
        ("Elena Ruiz", "people/elena-ruiz.md"),
        ("Uma Lind", "people/uma-lind.md"),
    ]
    assert at_stake(check_ins) == ("save", 2_500_000, "USD")


def test_one_quiet_client_is_said_by_name(database: sqlite3.Connection) -> None:
    keep(client("Elena Ruiz", 35))

    assert shown(database)["customer-check-ins"] == (
        "You haven't been in touch with Elena Ruiz, a client, for 35 days."
    )


def test_no_client_quiet_a_month_suggests_no_check_ins(database: sqlite3.Connection) -> None:
    keep(
        client("Elena Ruiz", 29),
        person("Kai Moto", "kai@contoso.com", relationship="client"),
        client("Uma Lind", 60, colleague=True),
        client(
            "Ned Gone",
            60,
            left_out={"by": "them", "source": "raw/2026/10/gm-9.md", "why": "Asked to stop"},
        ),
    )

    assert "customer-check-ins" not in shown(database)


def test_a_profile_with_only_mail_and_a_calendar_gets_suggestions_in_its_first_week(
    database: sqlite3.Connection,
) -> None:
    """Days in, no one is labelled and no deal is known: the people who wrote and wait on the
    user, and the meetings ahead, are enough."""
    keep(
        person("Noor Haddad", "noor@lumen.example", last_touch="2026-10-05", waiting_on_user=True),
        person("Theo Brandt", "theo@harbor.example", last_touch="2026-10-07", waiting_on_user=True),
    )
    maya(database)
    on_the_calendar(database, "Lumen intro", NOW + DAY, "noor@lumen.example")
    on_the_calendar(database, "Harbor demo", NOW + 3 * DAY, "theo@harbor.example")
    on_the_calendar(database, "Partner call", NOW + 5 * DAY, "jo@fieldline.example")

    assert shown(database) == {
        "replies-i-owe": "2 people are waiting on your reply, Noor Haddad the longest (4 days).",
        "week-ahead": (
            "You have 3 meetings with people outside your company in the next 7 days, the first"
            " with Noor Haddad tomorrow at 3 pm (Lumen intro), then Theo Brandt and"
            " jo@fieldline.example."
        ),
    }
