"""No migration holds a transaction statement of its own: `connect()` runs each migration in one
transaction (or a declared atomic batch in one), and a BEGIN, COMMIT or ROLLBACK inside would end
it early. A trigger's BEGIN ... END is part of its CREATE TRIGGER and passes."""

import re
import sqlite3
from pathlib import Path

MIGRATIONS = Path(__file__).resolve().parents[2] / "atlas" / "store" / "migrations"
TRANSACTION_WORDS = {"BEGIN", "COMMIT", "END", "ROLLBACK", "SAVEPOINT", "RELEASE"}


def _statements(sql: str) -> list[str]:
    """`sql`'s statements, each up to the `;` that completes it: a `;` in a string, a comment or a
    trigger's body completes none."""
    statements: list[str] = []
    current = ""
    for piece in re.split(r"(?<=;)", sql):
        current += piece
        if sqlite3.complete_statement(current):
            statements.append(current)
            current = ""
    return [*statements, current] if current.strip() else statements


def _first_word(statement: str) -> str:
    text = re.sub(r"/\*.*?\*/", " ", re.sub(r"--[^\n]*", " ", statement), flags=re.S)
    words = text.split()
    return words[0].rstrip(";").upper() if words else ""


def transaction_statements(sql: str) -> list[str]:
    """The statements of `sql` that begin, end or nest a transaction."""
    return [each.strip() for each in _statements(sql) if _first_word(each) in TRANSACTION_WORDS]


def test_no_migration_begins_or_ends_a_transaction() -> None:
    found = {
        path.name: statements
        for path in sorted(MIGRATIONS.glob("*.sql"))
        if (statements := transaction_statements(path.read_text()))
    }
    assert found == {}, (
        "take these out: connect() runs each migration in a transaction of its own, and adjacent "
        "files that must land together are an atomic batch in migrations/batches.json"
    )


def test_a_transaction_statement_is_found_and_a_triggers_body_is_not() -> None:
    sql = (
        "BEGIN TRANSACTION;\nCREATE TABLE a (id INTEGER);\n"
        "CREATE TRIGGER a_kept AFTER INSERT ON a\nBEGIN\n  SELECT 1;\nEND;\n"
        "-- a comment\ncommit;\n"
    )
    assert transaction_statements(sql) == ["BEGIN TRANSACTION;", "-- a comment\ncommit;"]


def test_a_transaction_statement_sharing_a_line_is_found() -> None:
    sql = "CREATE TABLE a (id INTEGER); COMMIT;\nINSERT INTO a VALUES (1); -- no; END here\n"
    assert transaction_statements(sql) == ["COMMIT;"]
