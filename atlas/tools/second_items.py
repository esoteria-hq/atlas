"""What work Atlas started itself is told when it would add a second Open item beside one it
should write onto (`open_items.add`): an open item citing one of its sources, or one other work
made or changed since it started."""

from __future__ import annotations

import json
import sqlite3
from typing import cast

from atlas.store import open_item_health, open_item_search, open_item_sources, open_items_file
from atlas.store import open_items as document
from atlas.tools.registry import JsonObject, ToolContext, tool_error


def guard_write(
    *raw: *tuple[JsonObject, ToolContext, document.Item | None, JsonObject, str, float, bool],
) -> str | None:
    """Enforce near-duplicate, orphan-active, and grounded-close invariants before writing."""
    args, context, before, values, task_id, now, user_directed = raw
    action = args.get("action")
    database = context.database
    if action == "add":
        goal_key = str(values.get("goal_key", ""))
        existing = database.execute(
            "SELECT 1 FROM open_items WHERE goal_key=? AND status='open'", (goal_key,)
        ).fetchone()
        if existing is None:
            observed = open_item_sources.observed(database, task_id)
            refs = [*cast(list[JsonObject], values.get("source_refs") or []), *observed]
            separate = frozenset(cast(list[str], args.get("separate_from") or []))
            dups = open_item_search.find_near_duplicates(
                database,
                text=str(values.get("text", "")),
                goal_key=goal_key,
                done_when=str(values.get("done_when", "")),
                people=cast(list[str], values.get("people") or []),
                notes=str(values.get("notes", "")),
                source_refs=refs,
                separate_from=separate,
            )
            if dups:
                return tool_error(
                    near_duplicate(database, dups, now), found=[dup.item.id for dup in dups]
                )
    if action in {"edit", "advance"} and before is not None:
        candidate = {**document.view(before), **values}
        if problem := open_item_health.orphan_clear_problem(database, before, candidate, now=now):
            return tool_error(problem)
    if action == "resolve" and args.get("resolution") == "fulfilled" and before is not None:
        observed = open_item_sources.observed(database, task_id)
        existing_refs = cast(list[JsonObject], document.view(before)["source_refs"])
        extra_refs = cast(list[JsonObject], values.get("source_refs") or [])
        if problem := open_item_health.close_gate_problem(
            database,
            before,
            evidence=str(args.get("evidence", "")),
            source_refs=[*existing_refs, *extra_refs, *observed],
            user_confirmed=bool(args.get("user_confirmed", False)),
            user_directed=user_directed,
        ):
            return tool_error(problem)
    return None


def apply_progress(
    database: sqlite3.Connection, item_id: str, args: JsonObject, *, task_id: str, now: float
) -> None:
    """Persist optional `steps` and `attempt` payloads and refresh OPEN_ITEMS.md on disk."""
    changed = False
    if "steps" in args and args["steps"] is not None:
        open_item_health.replace_steps(database, item_id, args["steps"], now=now)
        changed = True
    if "attempt" in args and args["attempt"] is not None:
        raw = args["attempt"]
        if not isinstance(raw, dict):
            raise ValueError("Provide attempt as an object with summary, outcome, and evidence.")
        attempt = cast(JsonObject, raw)
        open_item_health.record_attempt(
            database,
            item_id,
            summary=str(attempt.get("summary", "")),
            outcome=str(attempt.get("outcome", "")),
            evidence=str(attempt.get("evidence", "")),
            task_id=task_id,
            now=now,
        )
        changed = True
    if changed:
        open_items_file.write(database)


def hybrid_read(database: sqlite3.Connection, query: str, now: float, args: JsonObject) -> str:
    """Paraphrased hybrid lookup for `UpdateOpenItems` read with `query`."""
    limit = min(max(int(args.get("limit", 5)), 1), 50)
    include_closed = bool(args.get("include_closed", False))
    hits = open_item_search.search(
        database, query, limit=limit, include_closed=include_closed, now=now
    )
    matches = [
        {
            "id": hit.item.id,
            "version": hit.item.revision,
            "text": hit.item.text,
            "score": round(hit.score, 4),
            "matched_by": hit.matched_by,
        }
        for hit in hits
    ]
    return json.dumps({"matches": matches}, ensure_ascii=False)


def near_duplicate(
    database: sqlite3.Connection, matches: list[open_item_search.NearDuplicate], now: float
) -> str:
    """The refusal of a new item when an open item is a semantic or lexical near-duplicate."""
    found = [
        f'Item {match.item.id} ("{match.item.text}", version {match.item.revision}, '
        f"{match.reason} similarity {match.similarity:.2f}) reads:\n\n"
        f"{open_items_file.block_of(database, match.item.id, now=now)}"
        for match in matches
    ]
    ids = ", ".join(f'"{match.item.id}"' for match in matches)
    return (
        "Nothing was added: an open item already tracks nearly the same outcome.\n\n"
        + "\n\n".join(found)
        + "\nEdit the existing item with its id and version instead of adding a duplicate. "
        f"Only if yours is genuinely a separate outcome, write again with separate_from: [{ids}]."
    )


def found_first(database: sqlite3.Connection, shared: document.SharesASource, now: float) -> str:
    """The refusal of a second item: each open item citing one of its sources, as it reads now,
    to write onto, and how to add it anyway when it is really another thing."""
    found = [
        f"Item {item.id} cites {'; '.join(shown(ref) for ref in refs)}. It is at version "
        f"{item.revision} and reads:\n\n{open_items_file.block_of(database, item.id, now=now)}"
        for item, refs in shared.found
    ]
    ids = ", ".join(f'"{item.id}"' for item, _ in shared.found)
    return (
        "Nothing was added: an open item already cites a source of this one, so it is likely the "
        "same thing.\n\n" + "\n\n".join(found) + "\nWrite what you found onto the item it's about, "
        "with its id and version. Only if yours is really another thing, write the new block again "
        f"with separate_from: [{ids}]."
    )


def made_meanwhile(
    database: sqlite3.Connection, meanwhile: document.MadeMeanwhile, now: float
) -> str:
    """The refusal of a new item while other work made or changed open ones since this work started:
    each as it reads now, to write onto when it is the same thing, and how to add the new one when
    it isn't."""
    found = [
        f"Item {item.id} is at version {item.revision} and reads:\n\n"
        f"{open_items_file.block_of(database, item.id, now=now)}"
        for item in meanwhile.found
    ]
    ids = ", ".join(f'"{item.id}"' for item in meanwhile.found)
    return (
        "Nothing was added: other work of Atlas made or changed these open items since this work "
        "started, so one may be the same thing as yours.\n\n" + "\n\n".join(found) + "\nIf yours "
        "is one of them, write what you found onto it, with its id and version. Only if yours is "
        f"really another thing, write the new block again with separate_from: [{ids}]."
    )


def shown(ref: JsonObject) -> str:
    """A source as the block shows it (`open_items_file.shown_source`)."""
    source, connection, resource = key(ref)
    return open_items_file.shown_source(
        {"source": source, "connection_id": connection, "resource": resource}
    )


def key(ref: JsonObject) -> tuple[str, str, str]:
    return (str(ref.get("source")), str(ref.get("connection_id")), str(ref.get("resource")))
