"""A lifecycle declared once as data: a table's state column, the moves allowed between its states
and the named groups callers read in place of copied lists of states; and the one write that moves
a row, fenced on the states that may move to its target
(docs/adr/2026-11-10-every-lifecycle-is-declared-once.md). The declarations are
`atlas.store.lifecycles`."""

import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Expression:
    """A column's new value written as SQL (`epoch+1`) rather than passed as a value."""

    sql: str


@dataclass(frozen=True)
class Lifecycle[S: str, G: str]:
    """`table.column`'s states and moves: `moves` names every state, each with the states it may
    move to (a state with none is ended); `groups` are named sets of states callers read instead
    of spelling the states out. `starts` are the states a row is first written in (or an older
    release left it in); `rests` are those a row may stay in for good, where nothing Atlas owes it
    a move: its work is over, or it waits only on the user or a new event (their Continue, their
    answer, a reconnect). A row left long in any other state is stuck, since Atlas owes it a move
    (a run's end, a restart's settling, a check it runs). The store's tests hold every state to
    be reached from a start and to reach a rest. `literals` are the dotted names of the Literal
    types that spell the same states (the wire contract's among them), which the store's tests
    hold to the declaration. `unset` is the state a NULL in the column stands for (a run's ending
    is NULL while it goes), None when the column always holds a state."""

    table: str
    column: str
    moves: Mapping[S, tuple[S, ...]]
    groups: Mapping[G, tuple[S, ...]]
    starts: tuple[S, ...]
    rests: tuple[S, ...]
    literals: tuple[str, ...] = ()
    key: str = "id"
    unset: S | None = None

    def __post_init__(self) -> None:
        unknown = {
            state
            for named in (
                *self.moves.values(),
                *self.groups.values(),
                self.starts,
                self.rests,
                (self.unset,),
            )
            for state in named
            if state is not None and state not in self.moves
        }
        if unknown:
            raise ValueError(f"{self.where} names states it doesn't declare: {sorted(unknown)}")

    @property
    def where(self) -> str:
        return f"{self.table}.{self.column}"

    @property
    def states(self) -> tuple[S, ...]:
        return tuple(self.moves)

    @property
    def stored(self) -> tuple[S, ...]:
        """The states the column holds as values: every one but `unset`, which it holds as NULL."""
        return tuple(state for state in self.moves if state != self.unset)

    @property
    def ended(self) -> tuple[S, ...]:
        """The states no move leaves."""
        return tuple(state for state, to in self.moves.items() if not to)

    def sources(self, to: S) -> tuple[S, ...]:
        """The states that may move to `to`."""
        return tuple(state for state, targets in self.moves.items() if to in targets)

    def group(self, name: G) -> tuple[S, ...]:
        return self.groups[name]

    def sql(self, name: G) -> str:
        """The group `name` as an SQL list of literals, `('a','b')`, for a query to read."""
        return "(" + ",".join(f"'{state}'" for state in self.groups[name]) + ")"

    def move(
        self,
        database: sqlite3.Connection,
        row: object,
        to: S,
        *,
        sources: Iterable[S] | None = None,
        sets: Mapping[str, object] | None = None,
        where: str = "",
        args: Sequence[object] = (),
    ) -> bool:
        """Move the row whose key is `row` to `to`, setting `sets` with it, only while it is in a
        state that may move there (all of them, or those of `sources`) and `where` holds (an SQL
        condition, its values `args`). True when it moved; False when it wasn't in such a state
        (a lost race), never an error. Raises ValueError for a move the declaration doesn't
        allow, which is a mistake in the caller."""
        allowed = self.sources(to)
        froms = allowed if sources is None else tuple(sources)
        refused = [state for state in froms if state not in allowed]
        if not froms or refused:
            raise ValueError(f"{self.where} has no move from {refused or 'anywhere'} to {to!r}")
        assignments = [f"{self.column}=?"]
        values = list[object]([None if to == self.unset else to])
        for column, value in (sets or {}).items():
            if isinstance(value, Expression):
                assignments.append(f"{column}={value.sql}")
            else:
                assignments.append(f"{column}=?")
                values.append(value)
        held = [state for state in froms if state != self.unset]
        within = [f"{self.column} IN ({','.join('?' * len(held))})"] if held else []
        if len(held) < len(froms):
            within.append(f"{self.column} IS NULL")
        condition = f" AND ({where})" if where else ""
        return bool(
            database.execute(
                f"UPDATE {self.table} SET {','.join(assignments)} WHERE {self.key}=? "
                f"AND ({' OR '.join(within)}){condition}",
                [*values, row, *held, *args],
            ).rowcount
        )
