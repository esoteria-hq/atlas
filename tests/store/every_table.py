"""One row in every table of the migrated schema, each foreign key naming its parent's row: a
column's value is its parent's, else 1, 1.0 or '{}' by its type, or what `overrides` sets."""

import sqlite3
from functools import cache

_SHADOWS = ("_config", "_content", "_data", "_docsize", "_idx")

type Overrides = dict[str, dict[str, object]]

# A forgotten connection's id refuses every row naming it, so it can't be every other row's '{}'.
_APART: Overrides = {"forgotten_connections": {"id": "a forgotten connection"}}


def tables(database: sqlite3.Connection) -> list[str]:
    """Every table, but SQLite's own, the migrations' record and an FTS5 table's shadows."""
    rows = database.execute(
        "SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        " AND name<>'applied_migrations' ORDER BY name"
    ).fetchall()
    fts = {name for name, sql in rows if "USING FTS5" in (sql or "").upper()}
    return [
        name
        for name, _ in rows
        if not any(name == base + shadow for base in fts for shadow in _SHADOWS)
    ]


def fill(database: sqlite3.Connection, overrides: Overrides) -> None:
    overrides = {**_APART, **overrides}

    @cache
    def columns(table: str) -> list[tuple[str, str, int]]:
        return [
            (row[1], (row[2] or "").upper(), row[5])
            for row in database.execute(f"PRAGMA table_xinfo('{table}')")
            if row[6] == 0
        ]

    @cache
    def parents(table: str) -> dict[str, tuple[str, str]]:
        found: dict[str, tuple[str, str]] = {}
        for row in database.execute(f"PRAGMA foreign_key_list('{table}')"):
            parent, column, to = row[2], row[3], row[4]
            found[column] = (parent, to or next(c for c, _, key in columns(parent) if key))
        return found

    def value(table: str, column: str, seen: frozenset[tuple[str, str]]) -> object:
        if column in overrides.get(table, {}):
            return overrides[table][column]
        parent = parents(table).get(column)
        if parent and parent not in seen and parent != (table, column):
            return value(*parent, seen | {(table, column)})
        kind = next(k for c, k, _ in columns(table) if c == column)
        if "INT" in kind:
            return 1
        if any(word in kind for word in ("REAL", "FLOA", "DOUB")):
            return 1.0
        return "{}"

    database.execute("PRAGMA foreign_keys=OFF")
    database.execute("PRAGMA ignore_check_constraints=ON")
    try:
        for table in tables(database):
            names = [c for c, _, _ in columns(table)] or [
                row[1] for row in database.execute(f"PRAGMA table_info('{table}')")
            ]
            row = [value(table, name, frozenset()) for name in names]
            quoted = ",".join(f'"{name}"' for name in names)
            marks = ",".join("?" for _ in names)
            database.execute(f'INSERT OR IGNORE INTO "{table}" ({quoted}) VALUES ({marks})', row)
    finally:
        database.execute("PRAGMA ignore_check_constraints=OFF")
        database.execute("PRAGMA foreign_keys=ON")


def counts(database: sqlite3.Connection) -> dict[str, int]:
    return {
        table: database.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0]
        for table in tables(database)
    }
