"""Routines Atlas suggests, by work area: each template belongs to one, and the read asked for
one lists only its own. Operations' Overdue tasks shows only while three or more Open items whose
tracking the user hasn't stopped are past their deadline; Marketing's Weekly competitor brief
shows only while a company the user called a competitor has a site no routine of theirs watches."""

import json
import sqlite3
from typing import Any

from atlas.store import open_items, routine_suggestions
from atlas.store.connections import save_connection
from atlas.store.rolodex_pages import write
from atlas.store.routines import save as save_routine
from tests.store.rolodex_page_records import company, keep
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
        "customer-check-ins": "sales",
        "brief-before-meetings": "operations",
        "week-ahead": "operations",
        "weekly-pipeline-read": "sales",
        "stage-gate-deal-audit": "sales",
        "call-promise-tracker": "sales",
        "overnight-prospecting": "sales",
        "account-news": "sales",
        "manager-one-on-one-prep": "operations",
        "companies-to-contact": "sales",
        "renewals-closing-soon": "finance",
        "weekly-money-read": "finance",
        "weekly-competitor-brief": "marketing",
        "overdue-tasks": "operations",
    }


def called_a_competitor(name: str, **site: Any) -> None:
    """The user called `name` a competitor, and the Rolodex keeps their word as its page's label;
    `site` is its `domains` or `website`."""
    write(
        [company(name, labels=["competitor"], **site)],
        by="atlas",
        why="reading",
        users_word=f"{name} is a competitor.",
    )


def watching(database: sqlite3.Connection, *urls: str, deleted: bool = False) -> None:
    """A routine of the user's that watches the pages at `urls`."""
    routine = save_routine(
        database,
        routine_id=None,
        name="Page watch",
        instruction="Tell me what changed on the page.",
        schedule="0 9 * * *",
        timezone="UTC",
        enabled=True,
        next_at=NOW + DAY,
        now=NOW,
        trigger_json=json.dumps(
            {
                "kind": "schedule",
                "cron": "0 9 * * *",
                "timezone": "UTC",
                "watches": [{"kind": "page", "url": url} for url in urls],
            }
        ),
    )
    if deleted:
        database.execute("UPDATE routines SET deleted = 1 WHERE id = ?", (routine.id,))


def test_a_competitor_whose_site_nothing_watches_suggests_the_brief(
    database: sqlite3.Connection,
) -> None:
    called_a_competitor("Fieldline", domains=["fieldline.com"])

    brief = found(database, "weekly-competitor-brief")
    assert (brief.evidence, named(brief), at_stake(brief)) == (
        "Fieldline is a competitor and nothing watches its site.",
        [("Fieldline", "companies/fieldline.md")],
        None,
    )


def test_a_competitor_known_by_its_website_alone_has_a_site_too(
    database: sqlite3.Connection,
) -> None:
    called_a_competitor("Fieldline", website="https://www.fieldline.com/")

    assert shown(database)["weekly-competitor-brief"] == (
        "Fieldline is a competitor and nothing watches its site."
    )


def test_several_competitors_name_the_first_two_and_count_the_rest(
    database: sqlite3.Connection,
) -> None:
    for name in ("Fieldline", "Acme", "Globex", "Initech"):
        called_a_competitor(name, domains=[f"{name.lower()}.com"])
    watching(database, "https://globex.com/pricing")

    brief = found(database, "weekly-competitor-brief")
    assert (brief.evidence, named(brief)) == (
        "Acme, Fieldline and 1 more are competitors and nothing watches their sites.",
        [
            ("Acme", "companies/acme.md"),
            ("Fieldline", "companies/fieldline.md"),
            ("Initech", "companies/initech.md"),
        ],
    )


def test_a_routine_watching_a_page_on_the_competitors_site_stands_for_the_brief(
    database: sqlite3.Connection,
) -> None:
    called_a_competitor("Fieldline", domains=["fieldline.com"])
    watching(database, "https://www.fieldline.com/pricing")

    assert "weekly-competitor-brief" not in shown(database), (
        "the routine already watching its site brings what changes there"
    )


def test_a_deleted_routines_watch_no_longer_stands_for_the_brief(
    database: sqlite3.Connection,
) -> None:
    called_a_competitor("Fieldline", domains=["fieldline.com"])
    watching(database, "https://www.fieldline.com/pricing", deleted=True)

    assert "weekly-competitor-brief" in shown(database)


def test_no_competitor_with_a_site_suggests_no_brief(database: sqlite3.Connection) -> None:
    called_a_competitor("Acme")
    keep(company("Fieldline", domains=["fieldline.com"], relationship="vendor"))

    assert "weekly-competitor-brief" not in shown(database), (
        "a competitor with no site has nothing to read, and a vendor is no competitor"
    )
