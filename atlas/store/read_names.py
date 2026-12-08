"""Readable names for the ids a write's call names, from what the same work read before it."""

import json
import sqlite3
from dataclasses import dataclass
from typing import Any, cast

_ID_KEYS = ("id", "uuid")
NAME_KEYS = ("identifier", "title", "name", "displayName", "display_name", "subject", "label")
_MOST_STEPS = 200


@dataclass(frozen=True)
class CompletedStep:
    tool: str
    arguments_json: str
    answer: object

    @property
    def arguments(self) -> object:
        return _parsed(self.arguments_json)


def ids_in(arguments: object) -> set[str]:
    """Every value of a call held under a name saying it is an id (id, teamId, page_id, labelIds),
    as words."""
    found: set[str] = set()
    if isinstance(arguments, dict):
        for key, value in cast(dict[str, object], arguments).items():
            if names_an_id(key):
                found |= {str(one) for one in _each(value) if isinstance(one, str | int)}
            found |= ids_in(value)
    elif isinstance(arguments, list):
        for value in cast(list[object], arguments):
            found |= ids_in(value)
    return found


def steps_read(
    database: sqlite3.Connection, task_id: str, *, newest_first: bool, most: int
) -> list[tuple[str, object]]:
    """Each finished step of the work rooted where `task_id` is: its tool and its answer as data,
    at most `most` of them."""
    return [
        (step.tool, step.answer)
        for step in completed_steps(database, task_id, newest_first=newest_first, most=most)
    ]


def completed_steps(
    database: sqlite3.Connection, task_id: str, *, newest_first: bool, most: int
) -> list[CompletedStep]:
    """The recorded call and answer of each completed step in the same work."""
    rows = database.execute(
        "WITH RECURSIVE up(id,parent_id) AS (SELECT id,parent_id FROM tasks WHERE id=? UNION ALL "
        "SELECT t.id,t.parent_id FROM tasks t JOIN up ON t.id=up.parent_id), "
        "family(id) AS (SELECT id FROM up WHERE parent_id IS NULL UNION ALL "
        "SELECT t.id FROM tasks t JOIN family f ON t.parent_id=f.id) "
        "SELECT name, arguments, output FROM task_steps WHERE task_id IN (SELECT id FROM family) "
        "AND status='completed' AND output IS NOT NULL "
        f"ORDER BY rowid {'DESC' if newest_first else 'ASC'} LIMIT ?",
        (task_id, most),
    ).fetchall()
    return [
        CompletedStep(str(tool), str(arguments), _parsed(output))
        for tool, arguments, output in rows
    ]


def names_read(database: sqlite3.Connection, task_id: str, ids: set[str]) -> dict[str, str]:
    """The name of each of `ids` an answer the work rooted where `task_id` is read holds."""
    if not ids:
        return {}
    names: dict[str, str] = {}
    for _, answer in steps_read(database, task_id, newest_first=True, most=_MOST_STEPS):
        _collect(answer, ids, names)
    return names


def _collect(value: object, ids: set[str], names: dict[str, str]) -> None:
    if isinstance(value, dict):
        fields = cast(dict[str, Any], value)
        named = next((str(fields[k]) for k in _ID_KEYS if k in fields), None)
        name = next((fields[k] for k in NAME_KEYS if isinstance(fields.get(k), str)), None)
        if named in ids and named not in names and name and name.strip():
            names[named] = name.strip()
        for inner in fields.values():
            _collect(_parsed(inner), ids, names)
    elif isinstance(value, list):
        for inner in cast(list[object], value):
            _collect(_parsed(inner), ids, names)


def _parsed(value: object) -> object:
    if isinstance(value, str) and value[:1] in {"{", "["}:
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def names_an_id(key: str) -> bool:
    lowered = key.lower()
    return (
        lowered in {"id", "ids"} or lowered.endswith(("_id", "_ids")) or key.endswith(("Id", "Ids"))
    )


def _each(value: object) -> list[object]:
    return cast(list[object], value) if isinstance(value, list) else [value]
