"""Routines Atlas suggests, by work area: each template belongs to one, and the read asked for
one lists only its own. Operations' Overdue tasks shows only while three or more Open items whose
tracking the user hasn't stopped are past their deadline; Marketing's Weekly competitor brief is
driven through its routine runs in tests/api/test_routine_suggestions.py."""

import sqlite3
from typing import Any

from atlas.store import open_items, routine_suggestions
from atlas.store.connections import save_connection
from tests.store.test_routine_suggestions import DAY, NOW, at_stake, found, named, shown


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
