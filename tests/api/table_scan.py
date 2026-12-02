"""Looking through every table of the profile database for some words, as a test of Forget
everything does: what is left anywhere, not only where the code means to keep it."""

import sqlite3


def rows_holding(database: sqlite3.Connection, words: str) -> dict[str, int]:
    """Every table with a row whose text holds `words`, and how many rows."""
    found: dict[str, int] = {}
    tables = [
        name
        for (name,) in database.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
    ]
    for table in tables:
        columns = [row[1] for row in database.execute(f"PRAGMA table_info('{table}')")]
        if not columns:
            continue
        holds = " OR ".join(f'CAST("{column}" AS TEXT) LIKE ?' for column in columns)
        (count,) = database.execute(
            f'SELECT count(*) FROM "{table}" WHERE {holds}',
            [f"%{words}%"] * len(columns),
        ).fetchone()
        if count:
            found[table] = count
    return found
