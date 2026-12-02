"""Company lists: the companies Atlas's own lookups found for the rep, kept as a named list so the
people at them are found next by the list's id or name, never passing through the model."""

import json
import secrets
import sqlite3
from collections.abc import Sequence
from dataclasses import astuple, dataclass, fields
from typing import Any

from atlas.store.db import transaction


@dataclass(frozen=True)
class ListedCompany:
    """One company found, as a row holds it: its LinkedIn page (which people searches take), web
    address (a domain), industry, employee range, headquarters and, when a hiring search found
    it, how many matching jobs it posts."""

    name: str
    linkedin: str = ""
    website: str = ""
    industry: str = ""
    size: str = ""
    place: str = ""
    hiring: int | None = None


@dataclass(frozen=True)
class CompanyRow:
    # Its place in the list, from 1.
    row: int
    company: ListedCompany


@dataclass(frozen=True)
class CompanyList:
    id: str
    name: str
    ask: str
    created_at: float
    # How many companies it holds.
    size: int


_COLUMNS = tuple(field.name for field in fields(ListedCompany))
_LISTS = (
    "SELECT l.id, l.name, l.ask, l.created_at, COUNT(r.row) FROM company_lists l"
    " LEFT JOIN company_rows r ON r.list_id = l.id"
)


def make_company_list(
    database: sqlite3.Connection,
    *,
    name: str,
    ask: str,
    search: dict[str, Any],
    companies: Sequence[ListedCompany],
    session_id: str | None,
    tool_call_id: str = "",
    now: float,
) -> CompanyList:
    """A new list named `name` (with a number after it when another list has that name already)
    holding `companies` in order."""
    list_id = f"cl_{secrets.token_hex(5)}"
    columns = ", ".join(_COLUMNS)
    marks = ", ".join("?" for _ in _COLUMNS)
    with transaction(database):
        taken = {
            str(row[0]).casefold() for row in database.execute("SELECT name FROM company_lists")
        }
        unused, n = name.strip(), 1
        while unused.casefold() in taken:
            n += 1
            unused = f"{name.strip()} ({n})"
        database.execute(
            "INSERT INTO company_lists (id, name, ask, search, session_id, tool_call_id,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (list_id, unused, ask, json.dumps(search), session_id, tool_call_id, now),
        )
        database.executemany(
            f"INSERT INTO company_rows (list_id, row, {columns}) VALUES (?, ?, {marks})",
            [(list_id, row, *astuple(each)) for row, each in enumerate(companies, start=1)],
        )
    made = find_company_list(database, list_id)
    assert made is not None
    return made


def find_company_list(database: sqlite3.Connection, id_or_name: str) -> CompanyList | None:
    """The list with this id, else the newest with this name, ignoring case and spaces around."""
    wanted = id_or_name.strip()
    found = database.execute(
        f"{_LISTS} WHERE l.id = ? OR l.name = ? COLLATE NOCASE GROUP BY l.id"
        " ORDER BY l.id = ? DESC, l.created_at DESC LIMIT 1",
        (wanted, wanted, wanted),
    ).fetchone()
    return CompanyList(*found) if found else None


def company_lists(database: sqlite3.Connection) -> list[CompanyList]:
    """Every company list, newest first."""
    found = database.execute(f"{_LISTS} GROUP BY l.id ORDER BY l.created_at DESC, l.rowid DESC")
    return [CompanyList(*row) for row in found.fetchall()]


def company_rows(
    database: sqlite3.Connection, list_id: str, *, offset: int = 0, limit: int = -1
) -> list[CompanyRow]:
    """The list's companies in order, from `offset`, at most `limit` (-1: all)."""
    found = database.execute(
        f"SELECT row, {', '.join(_COLUMNS)} FROM company_rows WHERE list_id = ?"
        " ORDER BY row LIMIT ? OFFSET ?",
        (list_id, limit, offset),
    ).fetchall()
    return [CompanyRow(row, ListedCompany(*rest)) for row, *rest in found]
