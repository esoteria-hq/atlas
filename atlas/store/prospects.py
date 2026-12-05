"""Prospect lists: the people Atlas found for the rep to reach, kept as a named list every later
step takes by its id, read a page at a time, its rows dropped or kept by the rep's word. Someone
the rep left out (`atlas.store.left_out`) is never kept on one: left out after the list was made,
their row is dropped (`drop_left_out`) before any spend or send."""

import json
import re
import secrets
import sqlite3
from collections.abc import Sequence
from dataclasses import astuple, dataclass, fields
from typing import Any, Literal

from atlas.store.db import transaction
from atlas.store.left_out import LeftOutPerson, left_out_people


@dataclass(frozen=True)
class Prospect:
    """One person found, as a row holds them."""

    name: str
    title: str = ""
    company: str = ""
    # The company's web address, as a domain.
    website: str = ""
    place: str = ""
    linkedin: str = ""
    apollo_id: str = ""
    email: str = ""
    email_status: str = ""
    provider_record_id: str = ""
    # Looked up only when the rep asks; its status where it came from, or 'not_found'.
    phone: str = ""
    phone_status: str = ""


@dataclass(frozen=True)
class Research:
    """What research answered about a row's company: the rep's question, the answer, why, and
    where the answer came from."""

    question: str
    answer: str
    why: str = ""
    source: str = ""


@dataclass(frozen=True)
class ProspectRow:
    """A row of a list: its place in the list (from 1), the person, whether it is kept, and its
    research answer once it has one."""

    row: int
    prospect: Prospect
    kept: bool
    research: Research | None = None


@dataclass(frozen=True)
class ProspectList:
    id: str
    name: str
    ask: str
    source: str
    created_at: float
    # How many rows it has, and how many of them are kept.
    size: int
    kept: int


@dataclass(frozen=True)
class Made:
    list: ProspectList
    # How many people found were someone the rep left out, so never kept.
    left_out: int


@dataclass(frozen=True)
class RowsPage:
    rows: list[ProspectRow]
    # How many rows the filter matches in all.
    total: int


_PROSPECT_COLUMNS = tuple(field.name for field in fields(Prospect))
# A row as `_row` reads it.
_ROW = (
    f"row, kept, {', '.join(_PROSPECT_COLUMNS)}, research_question, research_answer,"
    " research_why, research_source"
)


def make_list(
    database: sqlite3.Connection,
    *,
    name: str,
    ask: str,
    source: str,
    search: dict[str, Any],
    people: Sequence[Prospect],
    session_id: str | None,
    tool_call_id: str = "",
    now: float,
    research: Sequence[Research | None] | None = None,
) -> Made:
    """A new list named `name` (with a number after it when another list has that name already)
    holding `people` in order, every row kept, but for anyone the rep left out: they are never
    put on it, and `Made.left_out` counts them."""
    left_out = left_out_people(database)
    if research is not None and len(research) != len(people):
        raise ValueError("Each observed person needs its matching research record.")
    keeping = [
        (person, research[index] if research is not None else None)
        for index, person in enumerate(people)
        if not is_left_out(person, left_out)
    ]
    list_id = f"pl_{secrets.token_hex(5)}"
    columns = ", ".join(_PROSPECT_COLUMNS)
    marks = ", ".join("?" for _ in _PROSPECT_COLUMNS)
    with transaction(database):
        name = _unused_name(database, name.strip())
        database.execute(
            "INSERT INTO prospect_lists (id, name, ask, source, search, session_id, tool_call_id,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (list_id, name, ask, source, json.dumps(search), session_id, tool_call_id, now),
        )
        database.executemany(
            f"INSERT INTO prospect_rows (list_id, row, {columns}) VALUES (?, ?, {marks})",
            [(list_id, n, *astuple(person)) for n, (person, _) in enumerate(keeping, start=1)],
        )
        write_research(
            database,
            list_id,
            [(n, found) for n, (_, found) in enumerate(keeping, start=1) if found is not None],
            now=now,
        )
    made = list_by_id(database, list_id)
    assert made is not None
    return Made(made, left_out=len(people) - len(keeping))


_LISTS = (
    "SELECT l.id, l.name, l.ask, l.source, l.created_at, COUNT(r.row), COALESCE(SUM(r.kept), 0)"
    " FROM prospect_lists l LEFT JOIN prospect_rows r ON r.list_id = l.id"
)


def list_by_id(database: sqlite3.Connection, list_id: str) -> ProspectList | None:
    found = database.execute(f"{_LISTS} WHERE l.id = ? GROUP BY l.id", (list_id,)).fetchone()
    return ProspectList(*found) if found else None


def find_list(database: sqlite3.Connection, id_or_name: str) -> ProspectList | None:
    """The list with this id, else the one with this name, ignoring case and spaces around."""
    wanted = id_or_name.strip()
    found = database.execute(
        f"{_LISTS} WHERE l.id = ? OR l.name = ? COLLATE NOCASE GROUP BY l.id"
        " ORDER BY l.id = ? DESC, l.created_at DESC LIMIT 1",
        (wanted, wanted, wanted),
    ).fetchone()
    return ProspectList(*found) if found else None


def prospect_lists(database: sqlite3.Connection) -> list[ProspectList]:
    """Every list, newest first."""
    found = database.execute(f"{_LISTS} GROUP BY l.id ORDER BY l.created_at DESC, l.rowid DESC")
    return [ProspectList(*row) for row in found.fetchall()]


def _unused_name(database: sqlite3.Connection, name: str) -> str:
    """`name`, or with the first number after it that no list's name has, ignoring case."""
    taken = {str(row[0]).casefold() for row in database.execute("SELECT name FROM prospect_lists")}
    unused, n = name, 1
    while unused.casefold() in taken:
        n += 1
        unused = f"{name} ({n})"
    return unused


def list_rows(
    database: sqlite3.Connection,
    list_id: str,
    *,
    kept: bool | None = True,
    has_email: bool | None = None,
    answer_is: Sequence[str] = (),
    offset: int = 0,
    limit: int = 25,
) -> RowsPage:
    """A page of a list's rows, in list order: the kept ones (`kept=False` the dropped ones,
    None both), with or without an email when `has_email` says, and only those whose research
    answer is one of `answer_is` when given (as `Choice.answer_is` matches)."""
    where = "list_id = ?"
    values: list[object] = [list_id]
    if kept is not None:
        where += " AND kept = ?"
        values.append(int(kept))
    if has_email is not None:
        where += " AND email != ''" if has_email else " AND email = ''"
    if answer_is:
        every = database.execute(
            f"SELECT {_ROW} FROM prospect_rows WHERE {where} ORDER BY row", values
        ).fetchall()
        fits = [row for row in map(_row, every) if _answers(row.research, tuple(answer_is))]
        end = None if limit < 0 else offset + limit
        return RowsPage(fits[offset:end], len(fits))
    found = database.execute(
        f"SELECT {_ROW} FROM prospect_rows WHERE {where} ORDER BY row LIMIT ? OFFSET ?",
        (*values, limit, offset),
    ).fetchall()
    (total,) = database.execute(
        f"SELECT COUNT(*) FROM prospect_rows WHERE {where}", values
    ).fetchone()
    return RowsPage([_row(found_row) for found_row in found], total)


type SheetColumn = Literal["name", "title", "company", "place", "email", "phone", "signal"]


@dataclass(frozen=True)
class Fill:
    """How full a list is: its kept rows, and how many of them hold each column (`signal` is a
    research answer)."""

    kept: int
    filled: dict[SheetColumn, int]


_FILLED: tuple[tuple[SheetColumn, str], ...] = (
    ("name", "name != ''"),
    ("title", "title != ''"),
    ("company", "company != ''"),
    ("place", "place != ''"),
    ("email", "email != ''"),
    ("phone", "phone != ''"),
    ("signal", "research_answer IS NOT NULL"),
)


def fills(database: sqlite3.Connection) -> dict[str, Fill]:
    """Each list's `Fill`, by its id; a list with no kept row isn't named."""
    sums = ", ".join(f"COALESCE(SUM({holds}), 0)" for _, holds in _FILLED)
    found = database.execute(
        f"SELECT list_id, COUNT(*), {sums} FROM prospect_rows WHERE kept = 1 GROUP BY list_id"
    )
    return {
        list_id: Fill(kept, {column: n for (column, _), n in zip(_FILLED, counts, strict=True)})
        for list_id, kept, *counts in found.fetchall()
    }


@dataclass(frozen=True)
class SheetRow:
    """A kept row as the list view shows it, and when its research answer was written (None for
    one written before that was kept)."""

    row: ProspectRow
    researched_at: float | None


def sheet_rows(
    database: sqlite3.Connection, list_id: str, *, offset: int, limit: int
) -> tuple[list[SheetRow], int]:
    """A page of the list's kept rows in list order, and how many kept rows it has in all."""
    found = database.execute(
        f"SELECT {_ROW}, research_at FROM prospect_rows WHERE list_id = ? AND kept = 1"
        " ORDER BY row LIMIT ? OFFSET ?",
        (list_id, limit, offset),
    ).fetchall()
    (total,) = database.execute(
        "SELECT COUNT(*) FROM prospect_rows WHERE list_id = ? AND kept = 1", (list_id,)
    ).fetchone()
    return [SheetRow(_row(row[:-1]), row[-1]) for row in found], total


def rows_without_email(
    database: sqlite3.Connection, list_id: str, *, rows: Sequence[int] = ()
) -> list[ProspectRow]:
    """The kept rows no app has been asked for an email yet, in list order: what a spend on
    emails covers. A row an app found no email for keeps that app's word and isn't asked again."""
    found = database.execute(
        f"SELECT {_ROW} FROM prospect_rows WHERE list_id = ? AND kept = 1"
        " AND email = '' AND email_status = '' ORDER BY row",
        (list_id,),
    ).fetchall()
    selected = set(rows)
    return [
        row
        for found_row in found
        if (row := _row(found_row)) and (not selected or row.row in selected)
    ]


def write_emails(
    database: sqlite3.Connection, list_id: str, found: Sequence[tuple[int, Prospect]]
) -> None:
    """Write each (row, the person as the app found them) onto the list, together: their email
    and the app's word on it (`email_status`), and their whole name, LinkedIn, place and company
    web address over the row's where the app gave them. A name with a part still hidden ("We***r")
    never replaces the row's."""
    with transaction(database):
        database.executemany(
            "UPDATE prospect_rows SET email = ?, email_status = ?,"
            " name = COALESCE(NULLIF(?, ''), name), linkedin = COALESCE(NULLIF(?, ''), linkedin),"
            " place = COALESCE(NULLIF(?, ''), place), website = COALESCE(NULLIF(?, ''), website)"
            " WHERE list_id = ? AND row = ?",
            [
                (
                    person.email,
                    person.email_status,
                    "" if "*" in person.name else person.name,
                    person.linkedin,
                    person.place,
                    person.website,
                    list_id,
                    row,
                )
                for row, person in found
            ],
        )


def rows_without_phone(database: sqlite3.Connection, list_id: str) -> list[ProspectRow]:
    """The kept rows no lookup has been asked for a phone yet, in list order."""
    found = database.execute(
        f"SELECT {_ROW} FROM prospect_rows WHERE list_id = ? AND kept = 1"
        " AND phone = '' AND phone_status = '' ORDER BY row",
        (list_id,),
    ).fetchall()
    return [_row(found_row) for found_row in found]


def write_phones(
    database: sqlite3.Connection, list_id: str, found: Sequence[tuple[int, str, str]]
) -> None:
    """Write each (row, phone, its status) onto the list, together; a miss has no phone and the
    status 'not_found', so isn't asked about again."""
    with transaction(database):
        database.executemany(
            "UPDATE prospect_rows SET phone = ?, phone_status = ? WHERE list_id = ? AND row = ?",
            [(phone, status, list_id, row) for row, phone, status in found],
        )


def rows_to_research(
    database: sqlite3.Connection, list_id: str, question: str, *, rows: Sequence[int] = ()
) -> list[ProspectRow]:
    """The kept rows (those numbered in `rows`, when given) without an answer to `question`
    (ignoring case and spaces around), in list order: what a research of the list covers."""
    found = database.execute(
        f"SELECT {_ROW} FROM prospect_rows WHERE list_id = ? AND kept = 1 ORDER BY row",
        (list_id,),
    ).fetchall()
    wanted = set(rows)
    asked = _folded(question)
    return [
        row
        for row in map(_row, found)
        if (not wanted or row.row in wanted)
        and (row.research is None or _folded(row.research.question) != asked)
    ]


def write_research(
    database: sqlite3.Connection,
    list_id: str,
    answers: Sequence[tuple[int, Research]],
    *,
    now: float,
) -> None:
    """Write each (row, research answer) onto the list, together, as written at `now`."""
    with transaction(database):
        database.executemany(
            "UPDATE prospect_rows SET research_question = ?, research_answer = ?,"
            " research_why = ?, research_source = ?, research_at = ? WHERE list_id = ? AND row = ?",
            [
                (found.question, found.answer, found.why, found.source, now, list_id, row)
                for row, found in answers
            ],
        )


@dataclass(frozen=True)
class Choice:
    """Which rows of a list the rep means: those numbered in `rows` or named in `names` (when
    either is given; a name an app hid part of, "Anna W***r", is named by any name it could be)
    that match every rule given. A rule's words match a row when any of them is
    in its field, ignoring case; `answer_is` when its research answer is one of them."""

    rows: tuple[int, ...] = ()
    names: tuple[str, ...] = ()
    title_has: tuple[str, ...] = ()
    company_has: tuple[str, ...] = ()
    place_has: tuple[str, ...] = ()
    has_email: bool | None = None
    # Research answers, such as "yes": a row matches when its answer is one of them or starts
    # with one as a word ("Yes, since 2021"), ignoring case.
    answer_is: tuple[str, ...] = ()

    def is_empty(self) -> bool:
        return self == Choice()

    def means(self, prospect_row: ProspectRow) -> bool:
        person = prospect_row.prospect
        named = any(_same_name(person.name, name) for name in self.names)
        if (self.rows or self.names) and not (prospect_row.row in self.rows or named):
            return False
        if self.has_email is not None and bool(person.email) != self.has_email:
            return False
        if self.answer_is and not _answers(prospect_row.research, self.answer_is):
            return False
        rules = ((self.title_has, person.title), (self.company_has, person.company))
        rules += ((self.place_has, person.place),)
        return all(_has_any(field, words) for words, field in rules if words)


type Action = Literal["drop", "keep", "keep_only"]


@dataclass(frozen=True)
class Chosen:
    # How many rows the choice meant, and how many of the list's rows changed.
    matched: int
    changed: int
    # How many rows to keep were someone the rep left out, so stayed dropped.
    left_out: int = 0


def choose(database: sqlite3.Connection, list_id: str, choice: Choice, action: Action) -> Chosen:
    """Drop the rows `choice` means, keep them, or keep only them and drop the rest; a row of
    someone the rep left out is never kept. Raises ValueError for an empty choice, which would
    mean every row."""
    if choice.is_empty():
        raise ValueError("Say which rows: by number, name or a rule.")
    every = {row.row: row for row in list_rows(database, list_id, kept=None, limit=-1).rows}
    meant = {n for n, row in every.items() if choice.means(row)}
    if action == "keep_only":
        wanted = {n: n in meant for n in every}
    else:
        wanted = dict.fromkeys(meant, action == "keep")
    left_out = left_out_people(database)
    refused = {n for n, keep in wanted.items() if keep and is_left_out(every[n].prospect, left_out)}
    wanted.update(dict.fromkeys(refused, False))
    changing = [n for n, keep in wanted.items() if every[n].kept != keep]
    with transaction(database):
        database.executemany(
            "UPDATE prospect_rows SET kept = ? WHERE list_id = ? AND row = ?",
            [(int(wanted[n]), list_id, n) for n in changing],
        )
    return Chosen(matched=len(meant), changed=len(changing), left_out=len(refused))


def drop_left_out(database: sqlite3.Connection, list_id: str) -> list[int]:
    """Drop the list's kept rows of anyone the rep left out since they were found, before
    anything is spent on or sent to them; the rows dropped, by number."""
    left_out = left_out_people(database)
    kept = list_rows(database, list_id, kept=True, limit=-1).rows
    dropped = [row.row for row in kept if is_left_out(row.prospect, left_out)]
    with transaction(database):
        database.executemany(
            "UPDATE prospect_rows SET kept = 0 WHERE list_id = ? AND row = ?",
            [(list_id, n) for n in dropped],
        )
    return dropped


def is_left_out(person: Prospect, left_out: Sequence[LeftOutPerson]) -> bool:
    """Whether someone found is someone the rep left out: the same email, or the same name at the
    same company (named alike, or at the web address of their email). A name an app hid part of
    ("Anna W***r") is the same as any name it could be."""
    return any(_is(person, known) for known in left_out)


def _is(person: Prospect, known: LeftOutPerson) -> bool:
    if known.email and person.email.strip().lower() == known.email:
        return True
    if not _same_name(person.name, known.name):
        return False
    if known.company and _folded(person.company) == _folded(known.company):
        return True
    domain = known.email.partition("@")[2]
    return bool(domain) and _folded(person.website).removeprefix("www.") == domain


def _same_name(found: str, known: str) -> bool:
    if not found.strip() or not known.strip():
        return False
    pattern = ".*".join(re.escape(part) for part in re.split(r"\*+", _folded(found)))
    return re.fullmatch(pattern, _folded(known)) is not None


def _folded(words: str) -> str:
    return " ".join(words.casefold().split())


def _answers(research: Research | None, answers: tuple[str, ...]) -> bool:
    if research is None:
        return False
    said = _folded(research.answer)
    first = re.split(r"[^\w]+", said, maxsplit=1)[0]
    return any(_folded(answer) in (said, first) for answer in answers if answer.strip())


def _has_any(field: str, words: tuple[str, ...]) -> bool:
    folded = field.casefold()
    return any(word.casefold().strip() in folded for word in words if word.strip())


def _row(found: tuple[Any, ...]) -> ProspectRow:
    row, kept, *rest = found
    person, (question, answer, why, source) = rest[:-4], rest[-4:]
    research = None if answer is None else Research(question or "", answer, why or "", source or "")
    return ProspectRow(row, Prospect(*person), bool(kept), research)
