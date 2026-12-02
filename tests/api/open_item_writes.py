"""An UpdateOpenItems call written in the store's old row shape (add, edit, advance, reopen,
resolve), made as the model makes it now: the item's whole block written with the version the item
has when the call is made, or the item closed by its id. A test keeps saying what an
item holds; the call goes through the block's checks as every model call does."""

import json
import re
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from typing import Any, cast

from atlas import config
from atlas.store import open_items
from atlas.store.db import connect

type Json = dict[str, Any]
type Arguments = Json | str | Callable[[Json], Json]

_WRITES = frozenset({"add", "edit", "advance", "reopen"})
_WHY = {"fulfilled": "done", "not_applicable": "not needed", "dropped": "dropped"}
_MOVE = {"user": "user", "them": "them", "atlas": "atlas", "none": "nobody", "nobody": "nobody"}


def file_call(arguments: Arguments) -> Arguments:
    """`arguments` as the call the model makes now: a write or close for an old change, computed
    when the call is made; anything else as it is."""
    if isinstance(arguments, str):
        return arguments
    if callable(arguments):
        made = arguments
        return lambda request: _as_file(made(request))
    if arguments.get("action") in _WRITES | {"resolve"}:
        return lambda request: _as_file(arguments)
    return arguments


def _as_file(arguments: Json) -> Json:
    action = arguments.get("action")
    if action == "resolve":
        resolution = str(arguments.get("resolution", "fulfilled"))
        merged = str(arguments.get("inactive_reason", ""))
        why = merged if merged.startswith("merged into ") else _WHY.get(resolution, "done")
        return {
            "action": "close",
            "id": arguments["id"],
            "why": why,
            "evidence": arguments.get("evidence", ""),
        }
    if action not in _WRITES:
        return arguments
    with closing(connect()) as database:
        current = open_items.get(database, str(arguments.get("id", "")))
    return {
        "action": "write",
        "block": block(arguments, current),
        **({"version": current.revision} if current else {}),
        "evidence": arguments.get("evidence", ""),
    }


def block(fields: Json, current: open_items.Item | None = None) -> str:
    """The item's whole block: `fields` over what `current` holds (a new item when None)."""
    zone = config.rep_timezone() or UTC

    def at(moment: object) -> str:
        # The old shape's "now": a time already past, which a write moves up to the engine's now
        # (whatever clock it runs on). The block's times are to the minute.
        seconds = 946_684_800.0 if moment == "now" else float(cast(float, moment))
        return datetime.fromtimestamp(seconds, zone).strftime("%Y-%m-%d %H:%M")

    def value(name: str, default: Any) -> Any:
        if name in fields:
            return fields[name]
        return getattr(current, name) if current is not None else default

    text = str(value("text", "An item"))
    heading = f"## {text}" + (f" (id: {current.id})" if current else "")
    deadline = value("deadline", None)
    given = fields.get("people")
    people: list[str] = (
        [str(person) for person in cast(list[object], given)]
        if given is not None
        else json.loads(current.people_json)
        if current
        else []
    )
    monitoring = str(value("monitoring", "active"))
    reason = str(value("inactive_reason", ""))
    tracking = monitoring if monitoring == "active" else f"{monitoring} ({reason or 'by the user'})"
    check_at = value("check_at", None)
    why = str(fields.get("check_reason") or fields.get("next") or value("check_reason", "")) or (
        "to look again"
    )
    next_check = f"{at(check_at)} ({why})" if check_at is not None else f"none ({why})"
    opened = current.created_at if current else datetime.now(UTC).timestamp()
    return "\n".join(
        [
            heading,
            f"- Done when: {value('done_when', 'It is over.')}",
            f"- Deadline: {at(deadline) if deadline is not None else 'none'}",
            f"- Opened: {datetime.fromtimestamp(opened, zone):%Y-%m-%d}",
            f"- People: {', '.join(people) or 'none'}",
            f"- Whose move: {_MOVE.get(str(value('waiting_on', 'none')), 'nobody')}",
            f"- Tracking: {tracking}",
            f"- Next check: {next_check}",
            *(
                [f"- Sources: {_sources(fields['source_refs'])}"]
                if fields.get("source_refs")
                else []
            ),
        ]
    )


def _sources(refs: list[Json]) -> str:
    """Each source as the file shows it: kind · account · id."""
    return "; ".join(f"{r['source']} · {r['connection_id']} · {r['resource']}" for r in refs)


def to_the_minute(moment: float) -> float:
    """A time as an item's block keeps it: to the minute."""
    return moment - moment % 60


def dynamic_file_call(arguments: Json) -> Callable[[Json], Json]:
    """The same call made through the tool catalog (CallDynamicTool), as a background run makes
    it."""
    return lambda request: {
        "namespace": "atlas",
        "toolName": "UpdateOpenItems",
        "arguments": _as_file(arguments),
    }


def raw_write(text: str, evidence: str = "") -> Callable[[Json], Json]:
    """A write of `text` exactly as given, with the version its item has when it is made."""

    def made(request: Json) -> Json:
        named = re.search(r"\(id: (?P<id>[0-9a-z-]+)\)", text.splitlines()[0])
        with closing(connect()) as database:
            current = open_items.get(database, named["id"]) if named else None
        version = {"version": current.revision} if current else {}
        return {"action": "write", "block": text, **version, "evidence": evidence}

    return made
