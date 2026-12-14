"""Exact source references are bounded evidence for matching, never authority."""

import json
import sqlite3
from typing import Any, cast

from atlas.store import tasks

MOST = 30
_FIELDS = {
    "source": 100,
    "connection_id": 200,
    "resource": 500,
    "version": 200,
    "url": 2000,
    "quote": 2000,
}


def normalize(value: object) -> list[dict[str, str]]:
    """Each source once: the first and the newest after it, `MOST` in all."""
    unique = _unique(value)
    return unique if len(unique) <= MOST else [unique[0], *unique[1 - MOST :]]


def pushed_out(value: object) -> list[dict[str, str]]:
    """The sources `normalize` leaves out of `value`: the oldest after the first, past `MOST`."""
    unique = _unique(value)
    return unique[1 : max(1, len(unique) - MOST + 1)]


def _unique(value: object) -> list[dict[str, str]]:
    if not isinstance(value, list):
        raise ValueError("Provide a list of exact source references.")
    refs = cast(list[object], value)
    result: dict[tuple[str, str, str], dict[str, str]] = {}
    for entry in refs:
        if not isinstance(entry, dict):
            raise ValueError("Each source reference must be an object.")
        ref = cast(dict[str, Any], entry)
        if set(ref) - _FIELDS.keys():
            raise ValueError("Source references require source, connection_id and resource.")
        for name, limit in _FIELDS.items():
            field = ref.get(name, "")
            if not isinstance(field, str) or len(field) > limit:
                raise ValueError("Keep source reference fields bounded: " + name)
            if name in {"source", "connection_id", "resource"} and not field.strip():
                raise ValueError("Provide an exact source identity: " + name)
        cleaned = {name: field for name, field in ref.items() if field}
        key = (ref["source"], ref["connection_id"], ref["resource"])
        result[key] = {**result.get(key, {}), **cleaned}
    return list(result.values())


def observed(database: sqlite3.Connection, task_id: str) -> list[dict[str, str]]:
    """The sources the changes whose work `task_id` is name, as an item cites them, the starting
    change first; [] for other work."""
    task = tasks.find(database, task_id)
    if task is None:
        return []
    root = tasks.root(database, task)
    rows = database.execute(
        "SELECT source,connection_id,resource,version,context_json "
        "FROM proactive_observations WHERE task_id=? ORDER BY received_at,rowid",
        (root.id,),
    ).fetchall()
    if not rows:
        return []
    source, connection = rows[0][0], rows[0][1]
    if source == "connection.discovery" and connection:
        from atlas.store import first_discovery

        batch = first_discovery.for_task(database, root.id)
        return [
            {"source": "mail.thread", "connection_id": connection, "resource": thread}
            for thread in (batch.threads if batch else [])
        ]
    found: list[dict[str, str]] = []
    for source, connection, resource, version, raw in rows:
        for ref in of_change(source, connection, resource, version, json.loads(raw)):
            if ref not in found:
                found.append(ref)
    return found


def of_change(
    source: str, connection: str, resource: str, version: str, context: dict[str, Any]
) -> list[dict[str, str]]:
    """The source a change names, as an item cites it: an email as its thread (an Outlook email
    as its message), anything else as itself; [] for a signed webhook, first discovery's batch and
    an item's own Next check."""
    if not connection or source in (
        "connection.discovery",
        "atlas.check",
        "atlas.round",
        "connection.ready",
    ):
        return []
    if source == "mail.changed":
        header = cast(dict[str, Any], context.get("message") or {})
        if isinstance(header.get("thread_id"), str):
            source, resource = "mail.thread", header["thread_id"]
    return [
        {"source": source, "connection_id": connection, "resource": resource, "version": version}
    ]


def meanwhile_since(database: sqlite3.Connection, root_id: str, created_at: float) -> float:
    """When `root_id` first began executing or last listed all open items, whichever is later."""
    since = float(created_at)
    first_run = database.execute(
        "SELECT MIN(started_at) FROM runs WHERE task_id=?", (root_id,)
    ).fetchone()
    if first_run and first_run[0] is not None:
        since = max(since, float(first_run[0]))
    last_list = database.execute(
        "SELECT MAX(tc.started_at) FROM trace_tool_calls tc "
        "JOIN runs r ON r.id=tc.run_id "
        "WHERE r.task_id=? AND tc.name='UpdateOpenItems' AND tc.ok=1 "
        "AND json_extract(tc.arguments,'$.action')='read' "
        "AND coalesce(json_extract(tc.arguments,'$.id'),'')=''",
        (root_id,),
    ).fetchone()
    if last_list and last_list[0] is not None:
        since = max(since, float(last_list[0]))
    return since


def handed_back_from(database: sqlite3.Connection, task_id: str) -> frozenset[str]:
    """Open item ids that handed back the observation triggering `task_id`."""
    if not task_id:
        return frozenset()
    task = tasks.find(database, task_id)
    root_id = tasks.root(database, task).id if task is not None else task_id
    rows = database.execute(
        "SELECT json_extract(context_json, '$.handed_back_from_item') "
        "FROM proactive_observations WHERE task_id = ?",
        (root_id,),
    ).fetchall()
    return frozenset(
        str(row[0])
        for row in rows
        if isinstance(row[0], str) and row[0] and row[0] != "__unscoped__"
    )
