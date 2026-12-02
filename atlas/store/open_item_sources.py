"""Exact source references are bounded evidence for matching, never authority. An item keeps
`MOST`: its first, the source it was founded on, and the newest after it. A repeating problem
(every red CI run) gathers one a run, and a 31st pushes out the oldest after the first instead of
refusing the write (`pushed_out` names it)."""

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
    """Each source once, where it first appears: the first and the newest after it, `MOST` in
    all."""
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
    """The sources the changes whose work `task_id` is name, as an item cites them: the change
    that started it, then each that joined it before it started (`observations.waiting_wake_up`);
    [] for other work."""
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
    """The source a change names, as an item cites it, with no task needed: an email as its thread
    (`mail.thread`; an Outlook email stays its message, `graph.mail`), anything else as itself;
    [] for a signed webhook, which has provenance but no connected app account, and for first
    discovery's batch, whose threads only its task knows (`observed`), and for an item's own Next
    check, which names the item outright."""
    if not connection or source in ("connection.discovery", "atlas.check"):
        return []
    if source == "mail.changed":
        header = cast(dict[str, Any], context.get("message") or {})
        if isinstance(header.get("thread_id"), str):
            source, resource = "mail.thread", header["thread_id"]
    return [
        {"source": source, "connection_id": connection, "resource": resource, "version": version}
    ]
