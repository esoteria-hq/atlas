"""Carrying the user's own words over from the old Rolodex's tables onto pages, once: labels,
notes, corrections, Left out, what someone is to them, colleagues and CRM links."""

import datetime
import sqlite3

from atlas.store.rolodex_carry_over import (
    OLD_TABLES,
    carried_over,
    carry_over,
    forget_old_tables,
)
from atlas.store.rolodex_history import history
from atlas.store.rolodex_pages import Change, read, write
from atlas.store.rolodex_people import left_out_of

TODAY = datetime.date(2026, 10, 23)
NOW = datetime.datetime(2026, 10, 23, 12, tzinfo=datetime.UTC).timestamp()


def _old_rolodex(database: sqlite3.Connection) -> None:
    database.executescript(
        """
        CREATE TABLE IF NOT EXISTS people (
            id TEXT PRIMARY KEY, first_name TEXT, last_name TEXT, relationship TEXT,
            relationship_by TEXT, colleague TEXT, left_out INTEGER, left_out_why TEXT,
            left_out_by TEXT, came_in TEXT, created_at REAL, updated_at REAL,
            archived_at REAL, company_id TEXT, folded_into TEXT, kind TEXT DEFAULT 'person'
        );
        CREATE TABLE IF NOT EXISTS handles (
            id INTEGER PRIMARY KEY AUTOINCREMENT, person_id TEXT, kind TEXT, value TEXT,
            created_at REAL
        );
        CREATE TABLE IF NOT EXISTS labels (
            person_id TEXT, label TEXT, created_at REAL
        );
        CREATE TABLE IF NOT EXISTS facts (
            id INTEGER PRIMARY KEY AUTOINCREMENT, subject TEXT, subject_id TEXT, field TEXT,
            value TEXT, rank TEXT, seen_at REAL, recorded_at REAL, status TEXT DEFAULT 'current'
        );
        CREATE TABLE IF NOT EXISTS touches (
            id TEXT PRIMARY KEY, kind TEXT, direction TEXT, at REAL, source_key TEXT,
            text TEXT, created_at REAL
        );
        CREATE TABLE IF NOT EXISTS touch_people (
            touch_id TEXT, person_id TEXT, role TEXT
        );
        CREATE TABLE IF NOT EXISTS companies (
            id TEXT PRIMARY KEY, name TEXT
        );
        CREATE TABLE IF NOT EXISTS crm_links (
            subject TEXT, subject_id TEXT, connection_id TEXT, crm_object TEXT, crm_id TEXT,
            rep_owns INTEGER, read_at REAL
        );
        CREATE TABLE IF NOT EXISTS rolodex_changes (
            only INTEGER PRIMARY KEY, count INTEGER NOT NULL DEFAULT 0
        );
        INSERT OR IGNORE INTO rolodex_changes (only, count) VALUES (1, 0);
        INSERT INTO people (id, first_name, last_name, relationship, relationship_by, colleague,
                            left_out, left_out_why, left_out_by, came_in, created_at, updated_at)
        VALUES ('p_1', 'Priya', 'Shah', 'client', 'user', NULL, 0, NULL, NULL, 'inbound', 1, 1),
               ('p_2', 'Tom', 'Reed', NULL, NULL, NULL, 1, 'asked me not to', 'user', 'inbound',
                1, 1),
               ('p_3', 'Lena', 'Ito', 'prospect', 'proof', NULL, 0, NULL, NULL, 'inbound', 1, 1);
        INSERT INTO handles (person_id, kind, value, created_at)
        VALUES ('p_1', 'email', 'priya@northwind.com', 1),
               ('p_2', 'email', 'tom@fabrikam.com', 1),
               ('p_3', 'email', 'lena@contoso.com', 1);
        INSERT INTO labels (person_id, label, created_at) VALUES ('p_1', 'VIP', 1);
        INSERT INTO facts (subject, subject_id, field, value, rank, seen_at, recorded_at)
        VALUES ('person', 'p_1', 'title', 'CRO', 'user', 1761000000, 1761000000);
        INSERT INTO touches (id, kind, direction, at, source_key, text, created_at)
        VALUES ('t_1', 'note', 'none', 1761100000, 'note:t_1', 'Prefers calls', 1761100000);
        INSERT INTO touch_people (touch_id, person_id, role) VALUES ('t_1', 'p_1', 'to');
        """
    )
    database.commit()


def test_the_users_words_land_on_pages_once(database: sqlite3.Connection) -> None:
    _old_rolodex(database)
    existing = (
        "---\nkind: person\nname: Priya Shah\nhandles: [priya@northwind.com]\n"
        "updated: 2026-10-22\n---\n\n# Priya Shah\n\nVP Sales at Northwind.\n"
        "\nUncertainties: none.\n"
    )
    write([Change("people/priya-shah.md", existing)], by="atlas", why="first fill")

    assert carry_over(database, today=TODAY, now=NOW) == 2

    priya = read("people/priya-shah.md")
    assert priya is not None and priya.top is not None
    assert priya.top.labels == ("VIP",)
    assert priya.top.fields["relationship"] == "client"
    assert "VP Sales at Northwind." in priya.text
    assert "**You said** (2025-10-20): their title is CRO." in priya.text
    assert "**You said** (2025-10-22): Prefers calls" in priya.text
    (tom,) = left_out_of(["tom@fabrikam.com"]).values()
    assert (tom.by, tom.why) == ("user", "asked me not to")
    assert read("people/lena-ito.md") is None
    assert history("people/priya-shah.md")[0].by == "user"
    assert carried_over()
    assert carry_over(database, today=TODAY, now=NOW) == 0


def test_carrying_over_keeps_the_pages_own_fields_as_written(database: sqlite3.Connection) -> None:
    # yaml.safe_load reads a `+14155550100` handle as a number.
    _old_rolodex(database)
    existing = (
        "---\nkind: person\nname: Priya Shah\nhandles: [priya@northwind.com, +14155550100]\n"
        "other_names: [007]\nupdated: 2026-10-22\n---\n\n# Priya Shah\n\nUncertainties: none.\n"
    )
    write([Change("people/priya-shah.md", existing)], by="atlas", why="first fill")

    carry_over(database, today=TODAY, now=NOW)

    priya = read("people/priya-shah.md")
    assert priya is not None and priya.top is not None
    assert priya.top.labels == ("VIP",)
    assert priya.top.fields["handles"] == ["priya@northwind.com", "+14155550100"]
    assert priya.top.fields["other_names"] == ["007"]


def test_carrying_over_again_after_a_crash_before_the_mark_adds_nothing_twice(
    database: sqlite3.Connection,
) -> None:
    _old_rolodex(database)
    carry_over(database, today=TODAY, now=NOW)
    log = read("log.md")
    assert log is not None
    unmarked = "".join(line for line in log.text.splitlines(True) if "carried over" not in line)
    write([Change("log.md", unmarked, log.version)], by="atlas", why="test")

    carry_over(database, today=TODAY, now=NOW)

    tom = read("people/tom-reed.md")
    assert tom is not None
    assert tom.text.count("## What you said (carried over)") == 1
    assert carried_over()


def test_emptying_the_old_tables_leaves_every_one_empty(database: sqlite3.Connection) -> None:
    _old_rolodex(database)

    forget_old_tables(database)

    there = {name for (name,) in database.execute("SELECT name FROM sqlite_master")}
    held = {
        table: database.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        for table in OLD_TABLES
        if table in there
    }
    assert "rolodex_changes" in held
    assert {table: rows for table, rows in held.items() if rows} == {}
