"""Every table in the migrated schema has a fate for Forget everything
(`store.forget_everything_tables`): a migration that adds a table fails here until it says what
the table holds of the user's words and what Forget everything does with it. A fate that names a
step names one that is declared, and a table said to go with another really hangs from it."""

import sqlite3

from atlas.store.forget_everything import DECLARED
from atlas.store.forget_everything_tables import TABLES
from atlas.store.forgetting import THE_SESSIONS, Forgotten, GoesWith, Scrubbed, Step, Thinned

_SHADOWS = ("_config", "_content", "_data", "_docsize", "_idx")


def _schema(database: sqlite3.Connection) -> set[str]:
    """Every table, but SQLite's own and an FTS5 table's shadows, which follow it."""
    rows = database.execute(
        "SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    ).fetchall()
    fts = {name for name, sql in rows if "USING FTS5" in (sql or "").upper()}
    return {
        name
        for name, _ in rows
        if not any(name == base + shadow for base in fts for shadow in _SHADOWS)
    }


def _hangs_from(database: sqlite3.Connection, table: str, parent: str) -> bool:
    """Whether deleting a row of `parent` takes `table`'s rows that hang from it: a chain of
    cascading foreign keys, or a trigger on a delete from a table on that chain."""
    chain, reached = [table], {table}
    while chain:
        child = chain.pop()
        for row in database.execute(f"PRAGMA foreign_key_list('{child}')"):
            if row[6] == "CASCADE" and row[2] not in reached:
                reached.add(row[2])
                chain.append(row[2])
    if parent in reached:
        return True
    triggers = database.execute(
        "SELECT sql FROM sqlite_master WHERE type='trigger' AND tbl_name=?", (parent,)
    ).fetchall()
    return any(" DELETE ON " in sql.upper() and table in sql for (sql,) in triggers)


def test_every_table_in_the_migrated_schema_has_a_fate(database: sqlite3.Connection) -> None:
    schema = _schema(database)

    assert sorted(schema - set(TABLES)) == [], "add each to store/forget_everything_tables.py"
    assert sorted(set(TABLES) - schema) == [], "a table the schema no longer has"


def test_every_step_a_fate_names_is_declared() -> None:
    declared = {each.name for each in DECLARED if isinstance(each, Step)} | {THE_SESSIONS}
    named = {
        table: fate.by
        for table, fate in TABLES.items()
        if isinstance(fate, Forgotten | Thinned | Scrubbed)
    }

    assert {table: by for table, by in named.items() if by not in declared} == {}


def test_a_table_that_goes_with_another_hangs_from_it(database: sqlite3.Connection) -> None:
    going = {table: fate.parent for table, fate in TABLES.items() if isinstance(fate, GoesWith)}

    assert {
        table: parent for table, parent in going.items() if not _hangs_from(database, table, parent)
    } == {}


def test_every_step_declared_has_a_name_of_its_own() -> None:
    names = [each.name for each in DECLARED if isinstance(each, Step)]

    assert sorted({name for name in names if names.count(name) > 1}) == []
