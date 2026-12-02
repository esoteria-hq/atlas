"""Every lifecycle is declared once (`atlas.store.lifecycles`): a declaration spells the same states
as its column's CHECK in the migrated schema and as the Literal types it names, every state column
with a CHECK is declared, and a declared move is the only one `move` makes
(docs/adr/2026-11-10-every-lifecycle-is-declared-once.md). Every state is reached from a start
and can reach a rest, and every move from every state lands, on each declared lifecycle's own
table, only where its declaration says."""

import importlib
import re
import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from itertools import product
from typing import Any, get_args

import pytest

from atlas.store import tasks
from atlas.store.db import connect
from atlas.store.lifecycle import Expression, Lifecycle
from atlas.store.lifecycles import DECLARED, TASKS
from tests.store import every_table
from tests.store.test_notifications import card_work

# State columns with a CHECK that no declaration covers yet. The list only shrinks: declaring one
# means taking it off (.scratch/state-machines/issues/06-declare-the-rest.md).
NOT_YET_DECLARED = frozenset(
    {
        # Retired with no writers: the old Rolodex's tables, routine proposals and knowledge
        # saves, kept until a later release drops them (CODING_STANDARDS.md, migrations).
        "commitments.status",
        "facts.status",
        "knowledge_saves.status",
        "llm_wiki_files.state",
        "llm_wiki_lines.status",
        "llm_wiki_matches.state",
        "llm_wiki_merges.state",
        "merges.state",
        "routine_proposals.state",
    }
)


def _checked_states(
    database: sqlite3.Connection, named: tuple[str, ...] = ("status", "state")
) -> dict[str, set[str]]:
    """Each column of these names (`status` or `state`) with a CHECK listing its values, by
    `table.column`."""
    found: dict[str, set[str]] = {}
    for table, sql in database.execute(
        "SELECT name, sql FROM sqlite_master WHERE type='table' AND sql IS NOT NULL"
    ):
        columns = {row[1] for row in database.execute(f"PRAGMA table_info('{table}')")}
        for column in named:
            listed = re.search(
                rf"CHECK\s*\((?:[^()]|\([^()]*\))*?\b{column}\s+IN\s*\(([^)]*)\)", sql, re.I
            )
            if column in columns and listed:
                found[f"{table}.{column}"] = set(re.findall(r"'([^']*)'", listed.group(1)))
    return found


def _literal_states(dotted: str) -> set[str]:
    module, name = dotted.rsplit(".", 1)
    alias = getattr(importlib.import_module(module), name)
    return set(get_args(alias.__value__))


@pytest.mark.parametrize("declared", DECLARED, ids=lambda declared: declared.where)
def test_a_declaration_spells_the_states_its_check_and_its_literals_do(
    declared: Lifecycle[Any, Any],
) -> None:
    with closing(connect()) as database:
        checked = _checked_states(database, (declared.column,))
    assert checked.get(declared.where) == set(declared.stored), (
        f"{declared.where}'s CHECK and its declaration in atlas/store/lifecycles.py name different "
        "states: a migration that changes the CHECK changes the declaration in the same commit"
    )
    for literal in declared.literals:
        assert _literal_states(literal) == set(declared.stored), (
            f"{literal} and {declared.where}'s declaration name different states"
        )


def _reached(declared: Lifecycle[Any, Any], froms: tuple[str, ...]) -> set[str]:
    """Every state a row in one of `froms` can come to by declared moves, `froms` among them."""
    seen, left = set(froms), list(froms)
    while left:
        for to in declared.moves[left.pop()]:
            if to not in seen:
                seen.add(to)
                left.append(to)
    return seen


@pytest.mark.parametrize("declared", DECLARED, ids=lambda declared: declared.where)
def test_every_state_is_reached_from_a_start_and_can_reach_a_rest(
    declared: Lifecycle[Any, Any],
) -> None:
    unreached = set(declared.states) - _reached(declared, declared.starts)
    assert not unreached, (
        f"{declared.where}: no row comes to {sorted(unreached)} from the states rows start in "
        f"{declared.starts}: declare the move that brings a row there, or the writer that adds "
        "rows in it as a start"
    )
    stuck = [
        state for state in declared.states if not _reached(declared, (state,)) & set(declared.rests)
    ]
    assert not stuck, (
        f"{declared.where}: a row in {stuck} can never come to a state it may rest in "
        f"{declared.rests}: declare the move that ends it, or say a row may rest there"
    )


def _value(declared: Lifecycle[Any, Any], state: str) -> str | None:
    return None if state == declared.unset else state


def _the_row(database: sqlite3.Connection, declared: Lifecycle[Any, Any]) -> object:
    """The key of a row of `declared`'s table in its first start, every row its foreign keys name
    there too (`every_table.fill`)."""
    kinds = {
        column[1]: str(column[2]).upper()
        for column in database.execute(f"PRAGMA table_xinfo('{declared.table}')")
    }
    assert declared.key in kinds, f"{declared.where}'s key {declared.key!r} isn't a column there"
    key = 7 if "INT" in kinds[declared.key] else "the-row"
    start = _value(declared, declared.starts[0])
    every_table.fill(database, {declared.table: {declared.key: key, declared.column: start}})
    return key


def _held(database: sqlite3.Connection, declared: Lifecycle[Any, Any], row: object) -> str | None:
    (held,) = database.execute(
        f"SELECT {declared.column} FROM {declared.table} WHERE {declared.key}=?", (row,)
    ).fetchone()
    return held


@contextmanager
def _standing_in(
    database: sqlite3.Connection, declared: Lifecycle[Any, Any], row: object, state: str
) -> Generator[None]:
    """The row put in `state` for the block, and everything the block wrote undone after it."""
    database.execute("BEGIN")
    try:
        database.execute(
            f"UPDATE {declared.table} SET {declared.column}=? WHERE {declared.key}=?",
            (_value(declared, state), row),
        )
        yield
    finally:
        database.execute("ROLLBACK")


def _move_once(
    database: sqlite3.Connection,
    declared: Lifecycle[Any, Any],
    row: object,
    checked: set[str],
    to: str,
    from_where_it_stands: bool,
) -> None:
    """One `move` to `to`, naming the state the row is in as its source or naming none: a
    declared move lands, any other raises or loses and leaves the row as it was, and the row
    holds a state its CHECK allows."""
    before = _held(database, declared, row)
    state = declared.unset if before is None else before
    allowed = to in declared.moves[state]
    refused = not declared.sources(to) or (from_where_it_stands and not allowed)
    sources = (state,) if from_where_it_stands else None
    if refused:
        with pytest.raises(ValueError, match="no move"):
            declared.move(database, row, to, sources=sources)
    else:
        moved = declared.move(database, row, to, sources=sources)
        assert moved == allowed, f"{declared.where}: move {state} -> {to} said {moved}"
    after = _held(database, declared, row)
    expected = _value(declared, to) if allowed and not refused else before
    assert after == expected, f"{declared.where}: {state} -> {to} left the row {after!r}"
    assert after in checked or (after is None and declared.unset is not None), (
        f"{declared.where} holds {after!r}, which its CHECK doesn't allow"
    )


@pytest.mark.parametrize("declared", DECLARED, ids=lambda declared: declared.where)
def test_every_move_from_every_state_lands_only_where_declared(
    declared: Lifecycle[Any, Any],
) -> None:
    with closing(connect()) as database:
        row = _the_row(database, declared)
        checked = _checked_states(database, (declared.column,))[declared.where]
        for start, to, from_where_it_stands in product(
            declared.states, declared.states, (True, False)
        ):
            with _standing_in(database, declared, row, start):
                _move_once(database, declared, row, checked, to, from_where_it_stands)


def test_every_state_column_with_a_check_is_declared() -> None:
    with closing(connect()) as database:
        checked = set(_checked_states(database))
    declared = {each.where for each in DECLARED}
    missing = sorted(checked - declared - NOT_YET_DECLARED)
    assert not missing, (
        f"{missing} keep a lifecycle in a CHECK with no declaration: declare each in "
        "atlas/store/lifecycles.py, add it to DECLARED, and write its states through its `move`"
    )
    assert not NOT_YET_DECLARED & declared, (
        f"{sorted(NOT_YET_DECLARED & declared)} are declared now: take them off NOT_YET_DECLARED"
    )
    assert checked >= NOT_YET_DECLARED, (
        f"{sorted(NOT_YET_DECLARED - checked)} have no CHECK any more: take them off "
        "NOT_YET_DECLARED"
    )


def test_a_declaration_naming_a_state_it_doesnt_declare_is_refused() -> None:
    with pytest.raises(ValueError, match="doesn't declare"):
        Lifecycle[str, str](
            table="t",
            column="state",
            moves={"open": ("closed",)},
            groups={},
            starts=("open",),
            rests=("open",),
        )
    with pytest.raises(ValueError, match="doesn't declare"):
        Lifecycle[str, str](
            table="t",
            column="state",
            moves={"open": ("open",)},
            groups={},
            starts=("ajar",),
            rests=("shut",),
        )


def test_ended_states_and_sources_come_from_the_moves() -> None:
    door = Lifecycle[str, str](
        table="doors",
        column="state",
        moves={"shut": ("open", "gone"), "open": ("shut",), "gone": ()},
        groups={"there": ("shut", "open")},
        starts=("shut",),
        rests=("shut", "gone"),
    )
    assert door.states == ("shut", "open", "gone")
    assert door.ended == ("gone",)
    assert door.sources("shut") == ("open",)
    assert door.group("there") == ("shut", "open")
    assert door.sql("there") == "('shut','open')"


def test_a_move_the_declaration_doesnt_allow_is_refused_and_writes_nothing() -> None:
    with closing(connect()) as database:
        task = card_work(database)
        tasks.finish(database, task, "completed", now=2, result="Done.")
        with pytest.raises(ValueError, match="no move"):
            TASKS.move(database, task.id, "failed", sources=("completed",))
        found = tasks.find(database, task.id)
        assert found is not None and found.status == "completed"


def test_a_move_from_a_state_that_cant_reach_its_target_loses_quietly() -> None:
    with closing(connect()) as database:
        task = card_work(database)
        tasks.finish(database, task, "completed", now=2, result="Done.")
        assert not TASKS.move(database, task.id, "failed", sets={"result": "Lost."})
        found = tasks.find(database, task.id)
        assert found is not None and (found.status, found.result) == ("completed", "Done.")


def test_a_move_writes_its_values_with_the_state() -> None:
    with closing(connect()) as database:
        task = card_work(database)
        assert TASKS.move(
            database,
            task.id,
            "waiting",
            sources=("running",),
            sets={"wait_reason": "budget", "owner": None, "epoch": Expression("epoch+1")},
            where="stop_requested=?",
            args=(0,),
        )
        found = tasks.find(database, task.id)
        assert found is not None
        assert (found.status, found.wait_reason, found.owner) == ("waiting", "budget", None)
        assert found.epoch == task.epoch + 1


def test_a_state_held_as_null_is_written_and_moved_from_as_null() -> None:
    with closing(connect()) as database:
        database.execute("CREATE TABLE doors (id TEXT PRIMARY KEY, state TEXT)")
        database.execute("INSERT INTO doors VALUES ('front', NULL), ('back', 'shut')")
        door = Lifecycle[str, str](
            table="doors",
            column="state",
            unset="open",
            moves={"open": ("shut",), "shut": ("open",)},
            groups={},
            starts=("open",),
            rests=("shut",),
        )
        assert door.stored == ("shut",)
        assert door.move(database, "front", "shut")
        assert not door.move(database, "front", "shut")
        assert door.move(database, "back", "open")
        held = dict(database.execute("SELECT id, state FROM doors").fetchall())
        assert held == {"front": "shut", "back": None}
