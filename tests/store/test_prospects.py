"""Prospect lists through the store on a real SQLite: making one, paging through it, keeping and
dropping rows, and people the rep left out never kept."""

import sqlite3
from collections.abc import Iterator

import pytest

from atlas.store.db import connect
from atlas.store.left_out import leave_out
from atlas.store.prospects import (
    Choice,
    Prospect,
    choose,
    find_list,
    list_by_id,
    list_rows,
    make_list,
    prospect_lists,
)


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    connection = connect()
    yield connection
    connection.close()


def person(n: int, **given: str) -> Prospect:
    return Prospect(
        name=given.get("name", f"Person {n}"),
        title=given.get("title", "Head of Sustainability"),
        company=given.get("company", f"Werk {n} GmbH"),
        website=given.get("website", f"werk{n}.de"),
        place=given.get("place", "Munich, Germany"),
        apollo_id=f"ap-{n}",
    )


def make(database: sqlite3.Connection, people: list[Prospect], name: str = "Sustainability"):
    return make_list(
        database,
        name=name,
        ask="heads of sustainability at German manufacturers",
        source="apollo",
        search={"person_titles": ["head of sustainability"]},
        people=people,
        session_id=None,
        now=100.0,
    )


def test_a_list_keeps_everyone_found_in_order_and_pages_through_them(
    database: sqlite3.Connection,
) -> None:
    made = make(database, [person(n) for n in range(1, 61)])

    first = list_rows(database, made.list.id, offset=0, limit=25)
    last = list_rows(database, made.list.id, offset=50, limit=25)

    assert (made.list.name, made.list.size, made.list.kept, made.left_out) == (
        "Sustainability",
        60,
        60,
        0,
    )
    assert first.total == 60
    assert [row.row for row in first.rows] == list(range(1, 26))
    assert first.rows[0].prospect == person(1)
    assert [row.row for row in last.rows] == list(range(51, 61))


def test_rows_are_dropped_by_a_rule_kept_again_by_name_and_read_by_whether_kept(
    database: sqlite3.Connection,
) -> None:
    made = make(
        database,
        [
            person(1, name="Anna Weber", title="Head of Sustainability"),
            person(2, name="Jonas Braun", title="Sustainability Assistant"),
            person(3, name="Lena Vogel", title="Assistant to the CEO"),
            person(4, name="Max Kraus", title="VP Sustainability", place="Berlin, Germany"),
        ],
    )

    dropped = choose(database, made.list.id, Choice(title_has=("assistant",)), "drop")
    again = choose(database, made.list.id, Choice(names=("jonas braun",)), "keep")
    kept = list_rows(database, made.list.id, kept=True)
    gone = list_rows(database, made.list.id, kept=False)

    assert (dropped.matched, dropped.changed) == (2, 2)
    assert (again.matched, again.changed) == (1, 1)
    assert [row.prospect.name for row in kept.rows] == ["Anna Weber", "Jonas Braun", "Max Kraus"]
    assert [(row.row, row.kept) for row in gone.rows] == [(3, False)]
    assert list_by_id(database, made.list.id).kept == 3  # pyright: ignore[reportOptionalMemberAccess] - the list was made above


def test_keeping_only_some_rows_drops_the_rest(database: sqlite3.Connection) -> None:
    made = make(
        database,
        [
            person(1, place="Munich, Germany"),
            person(2, place="Berlin, Germany"),
            person(3, place="Vienna, Austria"),
        ],
    )

    only = choose(
        database, made.list.id, Choice(rows=(1, 2, 3), place_has=("munich", "berlin")), "keep_only"
    )

    assert (only.matched, only.changed) == (2, 1)
    assert [row.row for row in list_rows(database, made.list.id).rows] == [1, 2]


def test_rows_are_read_by_whether_they_have_an_email(database: sqlite3.Connection) -> None:
    made = make(database, [person(1), Prospect(name="Eva Roth", email="eva@werk.de"), person(3)])

    with_email = list_rows(database, made.list.id, has_email=True)
    without = list_rows(database, made.list.id, has_email=False)

    assert [row.row for row in with_email.rows] == [2]
    assert (with_email.total, without.total) == (1, 2)


def test_people_the_rep_left_out_are_never_put_on_a_list(database: sqlite3.Connection) -> None:
    leave_out(database, email="anna.weber@werk1.de", name="Anna Weber", now=50.0)
    leave_out(database, name="Jonas Braun", company="Werk 2 GmbH", now=50.0)
    found = [
        # Apollo hides most of a last name until its email is bought.
        person(1, name="Anna W***r"),
        person(2, name="jonas braun", company="WERK 2 GMBH"),
        person(3, name="Jonas Braun", company="Another AG", website="another.de"),
        person(4, name="Anna Wolf"),
    ]

    made = make(database, found)

    assert made.left_out == 2
    assert [(row.row, row.prospect.name) for row in list_rows(database, made.list.id).rows] == [
        (1, "Jonas Braun"),
        (2, "Anna Wolf"),
    ]


def test_someone_left_out_after_the_list_was_made_is_never_kept_again(
    database: sqlite3.Connection,
) -> None:
    made = make(database, [person(1, name="Eva Roth"), person(2, name="Max Kraus")])
    choose(database, made.list.id, Choice(rows=(1, 2)), "drop")
    leave_out(database, name="Eva Roth", company="Werk 1 GmbH", now=150.0)

    kept = choose(database, made.list.id, Choice(rows=(1, 2)), "keep")

    assert (kept.matched, kept.changed, kept.left_out) == (2, 1, 1)
    assert [row.prospect.name for row in list_rows(database, made.list.id).rows] == ["Max Kraus"]


def test_lists_newest_first_found_by_id_or_name_and_a_name_used_already_gets_a_number(
    database: sqlite3.Connection,
) -> None:
    first = make(database, [person(1)], name="Sustainability")
    second = make(database, [person(2), person(3)], name="sustainability")
    other = make(database, [person(4)], name="CFOs in Austria")

    assert second.list.name == "sustainability (2)"
    assert [(found.name, found.size) for found in prospect_lists(database)] == [
        ("CFOs in Austria", 1),
        ("sustainability (2)", 2),
        ("Sustainability", 1),
    ]
    assert find_list(database, first.list.id) == first.list
    assert find_list(database, " cfos in austria ") == other.list
    assert find_list(database, "Sustainability (2)") == second.list
    assert find_list(database, "Nobody") is None
