"""A lifecycle declared once as data, and the one write that moves a row
(docs/adr/2026-11-10-every-lifecycle-is-declared-once.md)."""

import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Expression:
    sql: str


@dataclass(frozen=True)
class Lifecycle[S: str, G: str]:
    """`moves` names every state (one with no moves is ended); `starts` are the states a row is
    first written in; `rests` are those it may stay in for good, as Atlas owes it no move; `unset`
    is the state a NULL stands for, None when the column always holds a state."""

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
        return tuple(state for state in self.moves if state != self.unset)

    @property
    def ended(self) -> tuple[S, ...]:
        return tuple(state for state, to in self.moves.items() if not to)

    def sources(self, to: S) -> tuple[S, ...]:
        return tuple(state for state, targets in self.moves.items() if to in targets)

    def group(self, name: G) -> tuple[S, ...]:
        return self.groups[name]

    def sql(self, name: G) -> str:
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
        """True when it moved; False when it wasn't in a state that may move there (a lost race),
        never an error. Raises ValueError for a move the declaration doesn't allow."""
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
