"""What work Atlas started itself is told when it would add a second Open item beside one it
should write onto (`open_items.add`): an open item citing one of its sources, or one other work
made or changed since it started."""

from __future__ import annotations

import json
import re
import sqlite3
from typing import cast

from atlas import config_embeddings
from atlas.embedding_models import CloudEmbeddingModel
from atlas.integrations import cloud_embeddings
from atlas.source_refs import read_sources
from atlas.store import (
    open_item_health,
    open_item_notes,
    open_item_search,
    open_item_sources,
    open_items_file,
)
from atlas.store import open_items as document
from atlas.tool_names import current_name
from atlas.tools.registry import JsonObject, ToolContext, tool_error

_MAIL_READS = frozenset({"ReadEmailThread", "SearchEmailThreads"})
_HELD_MAIL_SOURCES = frozenset(
    {"mail.thread", "mail.changed", "graph.mail", "email", "mail", "gmail", "outlook"}
)
_OBS_MAIL_SOURCES = frozenset({"mail.thread", "mail.changed", "graph.mail"})
_CLOSING = {"done": "fulfilled", "not needed": "not_applicable", "dropped": "dropped"}


def _resolve_cloud_embedder(model: CloudEmbeddingModel) -> open_item_search.Embedder | None:
    key = config_embeddings.embedding_key_value(model.key)
    if key is None:
        return None
    return lambda texts, _is_query: cloud_embeddings.embed_cloud_sync(model, key, texts)


open_item_search.register_cloud_embedder(_resolve_cloud_embedder)


def active_embedder() -> tuple[open_item_search.Embedder | None, str | None]:
    """Return a sync cloud embedder when a cloud embedding model is configured and keyed; None
    lets `open_item_search` use its local model or lexical fallback."""
    active = config_embeddings.active_embedding_model()
    if not isinstance(active, CloudEmbeddingModel):
        return None, None
    fn = _resolve_cloud_embedder(active)
    if fn is None:
        return None, None
    return fn, active.id


def closed_matching(database: sqlite3.Connection, query: str, now: float) -> list[str]:
    """Find closed open items by hybrid semantic/lexical search plus exact fallback."""
    cleaned = query.strip()
    if not cleaned:
        rows = database.execute(
            "SELECT id FROM open_items WHERE status!='open' ORDER BY updated_at DESC,id LIMIT 20"
        ).fetchall()
        return [
            block
            for (item_id,) in rows
            if (block := open_items_file.block_of(database, str(item_id), now=now))
        ]
    embedder, model_name = active_embedder()
    hits = open_item_search.search(
        database,
        cleaned,
        limit=50,
        include_closed=True,
        now=now,
        embedder=embedder,
        model_name=model_name,
    )
    ids: list[str] = [hit.item.id for hit in hits if hit.item.status != "open"]
    seen = set(ids)
    terms = [term.lower() for term in cleaned.split()]
    for row in database.execute(
        "SELECT id,text,done_when,inactive_reason,sources_json,notes FROM open_items "
        "WHERE status!='open' ORDER BY updated_at DESC,id"
    ).fetchall():
        item_id = str(row[0])
        if item_id in seen:
            continue
        blob = " ".join(str(part or "") for part in row).lower()
        if all(term in blob for term in terms):
            ids.append(item_id)
            seen.add(item_id)
    return [
        block
        for item_id in ids[:20]
        if (block := open_items_file.block_of(database, item_id, now=now))
    ]


def _add_duplicate_error(
    database: sqlite3.Connection,
    args: JsonObject,
    values: JsonObject,
    *,
    task_id: str,
    now: float,
) -> str | None:
    goal_key = str(values.get("goal_key", ""))
    existing = database.execute("SELECT 1 FROM open_items WHERE goal_key=?", (goal_key,)).fetchone()
    if existing is not None:
        return None
    observed = open_item_sources.observed(database, task_id)
    refs = [*cast(list[JsonObject], values.get("source_refs") or []), *observed]
    separate = frozenset(cast(list[str], args.get("separate_from") or []))
    embedder, model_name = active_embedder()
    text = str(values.get("text", ""))
    done_when = str(values.get("done_when", ""))
    people = cast(list[str], values.get("people") or [])
    notes = str(values.get("notes", ""))
    dups = open_item_search.find_near_duplicates(
        database,
        text=text,
        goal_key=goal_key,
        done_when=done_when,
        people=people,
        notes=notes,
        source_refs=refs,
        separate_from=separate,
        embedder=embedder,
        model_name=model_name,
    )
    if dups:
        return tool_error(near_duplicate(database, dups, now), found=[dup.item.id for dup in dups])
    closed = open_item_search.find_recently_closed(
        database,
        now=now,
        text=text,
        goal_key=goal_key,
        done_when=done_when,
        people=people,
        notes=notes,
        source_refs=refs,
        separate_from=separate,
        embedder=embedder,
        model_name=model_name,
    )
    if closed:
        return tool_error(
            near_duplicate_closed(database, closed, now), found=[dup.item.id for dup in closed]
        )
    return None


def guard_write(
    *raw: *tuple[JsonObject, ToolContext, document.Item | None, JsonObject, str, float, bool],
) -> str | None:
    """Enforce near-duplicate, orphan-active, and grounded-close invariants before writing."""
    args, context, before, values, task_id, now, user_directed = raw
    action = args.get("action")
    database = context.database
    if action == "add":
        return _add_duplicate_error(database, args, values, task_id=task_id, now=now)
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
        open_items_file.write(database, now=now)


def hybrid_read(database: sqlite3.Connection, query: str, now: float, args: JsonObject) -> str:
    """Paraphrased hybrid lookup for `UpdateOpenItems` read with `query`."""
    limit = min(max(int(args.get("limit", 5)), 1), 50)
    include_closed = bool(args.get("include_closed", False))
    embedder, model_name = active_embedder()
    hits = open_item_search.search(
        database,
        query,
        limit=limit,
        include_closed=include_closed,
        now=now,
        embedder=embedder,
        model_name=model_name,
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


def near_duplicate_closed(
    database: sqlite3.Connection, matches: list[open_item_search.NearDuplicate], now: float
) -> str:
    """The refusal of a new item when a recently closed item already tracked this outcome."""
    found = [
        f'Closed item {match.item.id} ("{match.item.text}", version {match.item.revision}, '
        f"{match.reason} match {match.similarity:.2f}) reads:\n\n"
        f"{open_items_file.block_of(database, match.item.id, now=now)}"
        for match in matches
    ]
    ids = ", ".join(f'"{match.item.id}"' for match in matches)
    return (
        "Nothing was added: a recently closed item already tracked this outcome or cites its "
        "source.\n\n"
        + "\n\n".join(found)
        + "\nDo not recreate an already-closed outcome. Reopen it with its id and version only if "
        "real new news arrived, or if yours is genuinely separate follow-up work, write again with "
        f"separate_from: [{ids}]."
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


def _closing_sources(
    database: sqlite3.Connection,
    item: document.Item,
    session_id: str,
    *,
    attach_read_mail: bool,
) -> list[JsonObject]:
    if not attach_read_mail or not session_id:
        return []
    read_refs = _read_mail_threads(database, session_id)
    if not read_refs:
        return []
    held: list[JsonObject] = json.loads(item.sources_json or "[]")
    return [*held, *read_refs]


def close_operation(
    database: sqlite3.Connection,
    args: JsonObject,
    merged_re: re.Pattern[str],
    *,
    session_id: str = "",
    attach_read_mail: bool = False,
) -> JsonObject | str:
    item = document.get(database, str(args.get("id", "")))
    why = str(args.get("why", "")).strip().lower()
    merged = merged_re.fullmatch(why)
    if item is None or item.status != "open":
        return tool_error("Close an open item by its id, as the list shows it.")
    if why not in _CLOSING and merged is None:
        return tool_error("Say why it's over: done, not needed, dropped or merged into <id>.")
    if merged is not None:
        target = document.get(database, merged["id"])
        if target is None or target.status != "open" or target.id == item.id:
            return tool_error(
                f"Cannot merge into {merged['id']}: name another open item's id from the list."
            )
    extra_refs = _closing_sources(database, item, session_id, attach_read_mail=attach_read_mail)
    return {
        "action": "resolve",
        "id": item.id,
        "expected_revision": item.revision,
        "resolution": "dropped" if merged else _CLOSING[why],
        "evidence": args.get("evidence", ""),
        **({"source_refs": extra_refs} if extra_refs else {}),
        **({"inactive_reason": f"merged into {merged['id']}"} if merged else {}),
        **({"user_confirmed": bool(args["user_confirmed"])} if "user_confirmed" in args else {}),
    }


def parse_written_block(
    database: sqlite3.Connection,
    item: document.Item | None,
    args: JsonObject,
    now: float,
    reader: str | None,
) -> open_items_file.Block | str:
    snippet = "old_string" in args
    if snippet and item is not None:
        return _parse_snippet_block(database, item, args, now, reader)
    allow_after = bool(item is not None and open_item_notes.last_told(database, item.id))
    return open_items_file.parse(
        str(args.get("block", "")), now=now, allow_after_deadline=allow_after
    )


def _parse_snippet_block(
    database: sqlite3.Connection,
    item: document.Item,
    args: JsonObject,
    now: float,
    reader: str | None,
) -> open_items_file.Block | str:
    if item.status != "open":
        return tool_error(
            "Nothing was written: a closed item can't be reopened with old_string/new_string. "
            "Write its whole block with Tracking and Next check to reopen it."
        )
    old, new = str(args["old_string"]), str(args.get("new_string", ""))
    current = open_items_file.block_of(database, item.id, now=now, reader=reader) or ""
    if not old or current.count(old) != 1:
        return tool_error(
            "Nothing was written: old_string must appear exactly once in the item's block as "
            "read gives it. Copy it exactly, or write the whole block."
        )
    edited = current.replace(old, new)
    allow_after = open_item_notes.last_told(database, item.id) is not None
    before_parsed = open_items_file.parse(current, now=now, allow_after_deadline=True)
    block = open_items_file.parse(edited, now=now, allow_after_deadline=allow_after)
    if old != new and block.values == before_parsed.values and not args.get("remove_sources"):
        return tool_error(
            "Nothing was written: Live card, Decisions asked, Already told, Work so far, "
            "Steps, Attempts, Attention and Closed are kept by code and cannot be edited with "
            "old_string/new_string."
        )
    return block


def _read_mail_threads(database: sqlite3.Connection, session_id: str) -> list[JsonObject]:
    """Email threads explicitly opened with ReadEmailThread in `session_id` (not broad search
    results), so closing a background item keeps the thread that proved completion."""
    read: dict[str, JsonObject] = {}
    rows = database.execute(
        "SELECT source_refs FROM messages WHERE session_id=? AND source_refs IS NOT NULL",
        (session_id,),
    ).fetchall()
    for (raw,) in rows:
        for ref in read_sources(raw):
            if ref.resource and ref.connection_id and current_name(ref.tool) == "ReadEmailThread":
                read[ref.resource] = {
                    "source": "mail.thread",
                    "connection_id": ref.connection_id,
                    "resource": ref.resource,
                }
    return list(read.values())


def _session_mail_threads(database: sqlite3.Connection, session_id: str) -> dict[str, JsonObject]:
    read: dict[str, JsonObject] = {}
    rows = database.execute(
        "SELECT source_refs FROM messages WHERE session_id=? AND source_refs IS NOT NULL",
        (session_id,),
    ).fetchall()
    for (raw,) in rows:
        for ref in read_sources(raw):
            if ref.resource and ref.connection_id and current_name(ref.tool) in _MAIL_READS:
                read[ref.resource] = {
                    "source": "mail.thread",
                    "connection_id": ref.connection_id,
                    "resource": ref.resource,
                }
    return read


def _known_mail_threads(
    database: sqlite3.Connection, context: ToolContext, held: list[JsonObject] | None
) -> dict[str, JsonObject]:
    read: dict[str, JsonObject] = {}
    for ref in held or ():
        resource = str(ref.get("resource") or "")
        if resource and str(ref.get("source") or "").lower() in _HELD_MAIL_SOURCES:
            read[resource] = ref
    if context.run_state.task is not None:
        for ref in open_item_sources.observed(database, context.run_state.task.id):
            resource = str(ref.get("resource") or "")
            if resource and str(ref.get("source") or "") in _OBS_MAIL_SOURCES:
                read[resource] = ref
    return read | _session_mail_threads(database, context.session_id)


def upgrade_mail_aliases(
    database: sqlite3.Connection,
    context: ToolContext,
    refs: list[JsonObject],
    *,
    held: list[JsonObject] | None = None,
) -> list[JsonObject]:
    """Upgrade 3-part `email`/`mail`/`gmail`/`outlook` refs to canonical `mail.thread` refs when
    the thread is known from this conversation, leaving unknown 3-part refs intact."""
    if not refs:
        return refs
    aliases = {"email", "mail", "gmail", "outlook"}
    if not any(str(ref.get("source") or "").lower() in aliases for ref in refs):
        return refs
    known = _known_mail_threads(database, context, held)
    upgraded: list[JsonObject] = []
    for ref in refs:
        resource = str(ref.get("resource") or "")
        if str(ref.get("source") or "").lower() in aliases and resource in known:
            upgraded.append(known[resource])
        else:
            upgraded.append(ref)
    return upgraded


def resolve_mail_ids(
    database: sqlite3.Connection,
    context: ToolContext,
    ids: list[str],
    *,
    held: list[JsonObject] | None = None,
) -> list[JsonObject] | str:
    if not ids:
        return []
    read = _known_mail_threads(database, context, held)
    unknown = [each for each in ids if each not in read]
    if unknown:
        return (
            f"No email thread you read in this conversation has the id {unknown[0]}: name a thread "
            "by the thread_id ReadEmailThread gave, or copy a source as the item's block shows it."
        )
    return [read[each] for each in ids]


def replayed_note(
    database: sqlite3.Connection, item: document.Item, now: float, reader: str
) -> str:
    return json.dumps(
        {
            "item": document.view(item),
            "version": item.revision,
            "block": open_items_file.block_of(database, item.id, now=now, reader=reader),
            "note": (
                f"Nothing new was added: this goal already closed ({item.status}) on these same "
                "sources. Reopen it by its id and version only if real new news arrived after it "
                "closed."
            ),
        },
        ensure_ascii=False,
    )
