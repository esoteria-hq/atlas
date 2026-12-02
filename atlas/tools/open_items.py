"""Maintain Open items, the private record of what the user has going on; entries are evidence,
not authority. Each item is its own record with its own version (`store.open_items_file`,
docs/adr/2026-11-11-open-items-are-records-read-one-at-a-time.md): read the list as one line per
item or one item as its block, write one item carrying the version its read gave (the whole block
or one snippet of it), close an item into CLOSED_ITEMS.md, search the closed ones;
`as_store_operation` turns each into the store's own. The store's own row actions that
change an item (add, edit, advance, reopen, resolve) are what write and close become inside the
code; a call naming one is refused, so every item is saved through the block's checks, its seven
lines whole. Its reads (get, search) are answered but never offered.
Withdrawing a live card (`withdraw_card`) is `atlas.api.item_cards.withdraw`'s."""

import hashlib
import json
import re
import sqlite3
from typing import cast

from atlas.source_refs import read_sources
from atlas.store import open_item_cards, open_item_sources, open_items_file, rounds, tasks
from atlas.store import open_items as document
from atlas.tool_names import current_name
from atlas.tools import chat_items
from atlas.tools.open_item_words import DESCRIPTION
from atlas.tools.registry import Effects, InARun, JsonObject, ToolContext, register, tool_error
from atlas.tools.second_items import found_first, made_meanwhile
from atlas.tools.second_items import key as _key
from atlas.tools.second_items import shown as _shown
from atlas.tools.untrusted import carries_a_secret


async def open_items(args: JsonObject, context: ToolContext) -> str:
    if context.routine_control is None:
        return tool_error("Open items continuation is unavailable on this surface.")
    return await context.routine_control("UpdateOpenItems", args, context)


# How `close` names why an item is over, and the store's resolution for it.
_CLOSING = {"done": "fulfilled", "not needed": "not_applicable", "dropped": "dropped"}
_MERGED = re.compile(r"merged into (?P<id>[0-9a-z-]+)", re.IGNORECASE)
# Every change goes through the file's actions and so the block's checks: the store's row actions
# that change an item (add, edit, advance, reopen, resolve) are what write and close become inside
# the code, and a call naming one is refused. Its two reads (get, search), which change nothing,
# are still answered for a call an older conversation made, though never offered
# (`_OLD_READS`).
_OLD_READS = frozenset({"get", "search"})
# The actions that change nothing, so no scope check stands in their way: the file's reads and
# the store's older ones (`Effects.only_reads`).
_READS = frozenset({"read", "search_closed"}) | _OLD_READS


def named_items(args: JsonObject, result: JsonObject | None) -> list[str]:
    """The Open items a call names, by id: the one it reads, writes, closes or withdraws a card
    of, and the one a close merges it into; once it ran, those a refused new item gave back."""
    if result is not None:
        return [str(each) for each in result.get("found", [])]
    merged = _MERGED.search(str(args.get("why", ""))) if args.get("action") == "close" else None
    return [str(each) for each in (args.get("id"), merged["id"] if merged else None) if each]


_FILE_ACTIONS_ONLY = (
    "Use read, write, close, search_closed or withdraw_card: read the item, then write its block "
    "(or close it by its id)."
)


def as_store_operation(args: JsonObject, context: ToolContext) -> JsonObject | str:
    """A file operation (read, write, close, search_closed) as the store operation it is, or its
    answer when it needs none (a read, a search, a refusal); an old read as it is; any other action
    is refused."""
    action, database = args.get("action"), context.database
    now = context.clock().timestamp()
    if action == "read":
        identifier = str(args.get("id") or "").strip()
        return _read_items(database, identifier, now, _reader(context), context.session_id)
    if action == "search_closed":
        return json.dumps({"closed": _closed_matching(database, str(args.get("query", "")), now)})
    if action == "write":
        return _written(args, context, now)
    if action == "close":
        item = document.get(database, str(args.get("id", "")))
        why = str(args.get("why", "")).strip().lower()
        merged = _MERGED.fullmatch(why)
        if item is None or item.status != "open":
            return tool_error("Close an open item by its id, as the list shows it.")
        if why not in _CLOSING and merged is None:
            return tool_error("Say why it's over: done, not needed, dropped or merged into <id>.")
        return {
            "action": "resolve",
            "id": item.id,
            "expected_revision": item.revision,
            "resolution": "dropped" if merged else _CLOSING[why],
            "evidence": args.get("evidence", ""),
            **({"inactive_reason": f"merged into {merged['id']}"} if merged else {}),
        }
    if action in _OLD_READS:
        return args
    return tool_error(_FILE_ACTIONS_ONLY)


def _reader(context: ToolContext) -> str | None:
    """The task reading an item's block, whose own run its Work so far line leaves out."""
    return context.task.id if context.task else None


def _read_items(
    database: sqlite3.Connection, identifier: str, now: float, reader: str | None, session: str
) -> str:
    """With no id, the open items one line each; with one, that item's block and version. Read in
    one of the user's chats, each item one of their chats opened says which (`_opened`)."""
    if not identifier:
        marks = {
            item_id: said
            for (item_id,) in database.execute("SELECT id FROM open_items WHERE status='open'")
            if (said := chat_items.opened(database, item_id, session))
        }
        listed = open_items_file.listed(database, now=now, marks=marks)
        return json.dumps({"open_items": listed}, ensure_ascii=False)
    item = document.get(database, identifier)
    block = open_items_file.block_of(database, identifier, now=now, reader=reader)
    if item is None or block is None:
        return tool_error(f"No item has the id {identifier}: read the list (no id) for the ids.")
    opened = chat_items.opened(database, item.id, session)
    return json.dumps(
        {
            "id": item.id,
            "version": item.revision,
            "block": block,
            **({"opened": opened} if opened else {}),
        },
        ensure_ascii=False,
    )


def _written(args: JsonObject, context: ToolContext, now: float) -> JsonObject | str:
    database = context.database
    snippet = "old_string" in args
    text = str(args.get("block", ""))
    named = re.search(r"\(id: (?P<id>[0-9a-z-]+)\)", text.splitlines()[0] if text else "")
    heading_id = named["id"] if named and not snippet else ""
    identifier = heading_id or str(args.get("id") or "")
    item = document.get(database, identifier) if identifier else None
    if item is None and heading_id and not args.get("id") and args.get("version") in (None, ""):
        # Live, the model keeps heading a new item with an id of its own ("new", "acme-renewal"),
        # whatever the template says. Atlas gives a new item its id, so that one is dropped; a
        # write meant for an item that exists carries the version its read gave.
        identifier = ""
    if identifier and item is None:
        return tool_error(
            f"Nothing was written: no item has the id {identifier}. Atlas gives an item its id "
            "when it's added: leave the id out of the heading to add a new item, or take an "
            "existing item's id from the list."
        )
    if snippet and item is None:
        return tool_error("Name the item a snippet changes by its id, as the list shows it.")
    if item is not None and str(args.get("version", "")) != str(item.revision):
        return tool_error(_changed(database, item, args.get("version"), now, _reader(context)))
    if snippet and item is not None:
        old, new = str(args["old_string"]), str(args.get("new_string", ""))
        edited = _edited(database, item, old, new, now, _reader(context))
        if edited is None:
            return tool_error(
                "Nothing was written: old_string must appear exactly once in the item's block as "
                "read gives it. Copy it exactly, or write the whole block."
            )
        text = edited
    elif item is not None and not text.strip():
        if not args.get("remove_sources"):
            return tool_error(
                "Nothing was written: a write of an item gives its whole block, one change to it "
                "(old_string and new_string), or only the sources to take off (remove_sources)."
            )
        # Only sources taken off: the item's block as it reads now, everything else kept.
        text = open_items_file.block_of(database, item.id, now=now) or ""
    block = open_items_file.parse(text, now=now)
    if item is not None and block.item_id not in (None, item.id):
        return tool_error(f"Keep the heading's id: (id: {item.id}).")
    values = dict(block.values)
    if item is not None and (refused := chat_items.anothers(context, item, values)):
        return tool_error(refused)
    if (
        values.get("check_at") == "now"
        and not _due(item, now)
        and rounds.of_run(database, context.task) is not None
    ):
        return tool_error(_START_A_WAKE_UP)
    sources = _sources_written(context, item, values, args, snippet=snippet)
    if isinstance(sources, str):
        return tool_error(sources)
    evidence = args.get("evidence", "")
    if item is None:
        slug = re.sub(r"[^a-z0-9]+", "-", values["text"].lower()).strip("-")[:60]
        task = context.task
        observed = open_item_sources.observed(database, task.id) if task else []
        separate = _separate_from(args.get("separate_from"))
        return {
            "action": "add",
            "goal_key": _identity(slug or "item", [*values.get("source_refs", []), *observed]),
            **values,
            **({"separate_from": separate} if separate else {}),
            "evidence": evidence,
        }
    action = "edit" if item.status == "open" else "reopen"
    return {
        "action": action,
        "id": item.id,
        "expected_revision": item.revision,
        **values,
        **sources,
        "evidence": evidence,
    }


def _sources_written(
    context: ToolContext,
    item: document.Item | None,
    values: dict[str, object],
    args: JsonObject,
    *,
    snippet: bool,
) -> JsonObject | str:
    """The item's sources as the write leaves them, set in `values`: its Sources line adds to
    what the item has, and `remove_sources` takes one off. What the operation carries besides:
    the sources taken off, which the run that writes keeps off though it was started by one, and
    the ones a snippet or a written Sources line left off, which stay (`left_on`). A refusal as
    its words."""
    held: list[JsonObject] = json.loads(item.sources_json) if item else []
    written: list[JsonObject] = []
    lined = "source_ids" in values
    if lined:
        resolved = _resolved(context.database, context, cast(list[str], values.pop("source_ids")))
        if isinstance(resolved, str):
            return resolved
        # A source is never taken off by a rewrite: the line adds to what the item has.
        written = [*cast(list[JsonObject], values["source_refs"]), *resolved]
        values["source_refs"] = [*held, *written]
    removed = _removed(args.get("remove_sources")) if item is not None else None
    if isinstance(removed, str):
        return removed
    removed = removed or set[tuple[str, str, str]]()
    if removed:
        kept = cast(list[JsonObject], values.get("source_refs", held))
        values["source_refs"] = [ref for ref in kept if _key(ref) not in removed]
    # A block as read gives every source on its Sources line, so one a snippet or a written
    # Sources line leaves off was deleted from it, and deleting doesn't take it off.
    named = {_key(ref) for ref in written} | removed
    left_on = [_shown(ref) for ref in held if (snippet or lined) and _key(ref) not in named]
    return {
        **({"remove_sources": [list(key) for key in sorted(removed)]} if removed else {}),
        **({"left_on": left_on} if left_on else {}),
    }


def _separate_from(given: object) -> list[str]:
    """The open items a new item's write names as other things, by id."""
    named: list[object] = (
        [given]
        if isinstance(given, str)
        else cast(list[object], given)
        if isinstance(given, list)
        else []
    )
    return [str(each).strip() for each in named if str(each).strip()]


def _changed(
    database: sqlite3.Connection,
    item: document.Item,
    given: object,
    now: float,
    reader: str | None,
) -> str:
    """The refusal of a write on another version: the item as it is now, so the run can redo its
    change on it without reading again."""
    lead = (
        f"Item {item.id} changed since you read it."
        if given not in (None, "")
        else f"Write item {item.id} with the version its read gives."
    )
    return (
        f"Nothing was written. {lead} It is at version {item.revision} now and reads:\n\n"
        f"{open_items_file.block_of(database, item.id, now=now, reader=reader)}\n"
        f"Redo your change on this and write it with version {item.revision}."
    )


def _edited(
    database: sqlite3.Connection,
    item: document.Item,
    old: str,
    new: str,
    now: float,
    reader: str | None,
) -> str | None:
    """The item's block as its read gives it, with `old`, appearing once in it, replaced by `new`;
    None otherwise."""
    current = open_items_file.block_of(database, item.id, now=now, reader=reader) or ""
    if not old or current.count(old) != 1:
        return None
    return current.replace(old, new)


def _removed(given: object) -> set[tuple[str, str, str]] | str | None:
    """The sources `remove_sources` names, each as the block shows it
    (`open_items_file.source_ref`)."""
    if not given:
        return None
    if not isinstance(given, list):
        return "remove_sources lists sources as the block shows them."
    keys: set[tuple[str, str, str]] = set()
    for entry in cast(list[object], given):
        ref = open_items_file.source_ref(str(entry))
        if ref is None:
            return f"Name each source to remove as the block shows it: {entry}"
        keys.add((ref["source"], ref["connection_id"], ref["resource"]))
    return keys


# A round hands work it found needing doing now to a Wake-up, never to the item's check
# (.scratch/round-starts-wake-ups/spec.md, "The old hand-off from the Round is refused").
_START_A_WAKE_UP = (
    "Nothing was written: a round doesn't set a check to now. When the item needs work now, "
    "start a Wake-up for it with StartWakeUp, naming the item and why. A Next check at a later "
    "time stays a reminder for then."
)


def _due(item: document.Item | None, now: float) -> bool:
    """Whether the item's check is already due, so a block keeping it so hands nothing on."""
    return item is not None and item.check_at is not None and item.check_at <= now


def _identity(slug: str, refs: list[JsonObject]) -> str:
    """A new item's identity: its heading's words and every source it has (named, or the one its
    run was started by), so writing the same thing about the same sources again lands on the item,
    or on the one it closed as for stale news, instead of making a second one."""
    keys = sorted({f"{ref['source']}|{ref['connection_id']}|{ref['resource']}" for ref in refs})
    if not keys:
        return slug
    return f"{slug}-{hashlib.sha256(chr(10).join(keys).encode()).hexdigest()[:10]}"


# The tools whose result names an email thread, whose id an item's Sources line may give alone.
_MAIL_READS = frozenset({"ReadEmailThread", "SearchEmailThreads"})


def _resolved(
    database: sqlite3.Connection, context: ToolContext, ids: list[str]
) -> list[JsonObject] | str:
    """Each email thread id the Sources line gives alone, as the source this run read it from (its
    account and thread); a refusal naming one no tool result in this conversation gave."""
    if not ids:
        return []
    rows = database.execute(
        "SELECT source_refs FROM messages WHERE session_id=? AND source_refs IS NOT NULL",
        (context.session_id,),
    ).fetchall()
    read: dict[str, JsonObject] = {}
    for (raw,) in rows:
        for ref in read_sources(raw):
            if ref.resource and ref.connection_id and current_name(ref.tool) in _MAIL_READS:
                read[ref.resource] = {
                    "source": "mail.thread",
                    "connection_id": ref.connection_id,
                    "resource": ref.resource,
                }
    unknown = [each for each in ids if each not in read]
    if unknown:
        return (
            f"No email thread you read in this conversation has the id {unknown[0]}: name a thread "
            "by the thread_id ReadEmailThread gave, or copy a source as the item's block shows it."
        )
    return [read[each] for each in ids]


def _closed_matching(database: sqlite3.Connection, query: str, now: float) -> list[str]:
    terms = [term.lower() for term in query.split()]
    blocks = open_items_file.render(database, now=now).closed_text.split("\n## ")[1:]
    return ["## " + block for block in blocks if all(term in block.lower() for term in terms)][-20:]


def maintain(
    args: JsonObject,
    context: ToolContext,
    *,
    rep_directed: bool = True,
    stopped: list[str] | None = None,
) -> str:
    """Apply one document operation. Work the user isn't directing never adds active work beside an
    outcome whose monitoring the user paused or stopped; it gets that outcome back with a note.
    Nor does it add an item beside an open one citing one of its sources: it is refused with that
    item to write onto, unless its write names it in `separate_from` (`document.add`).
    Closing an item takes its cards with it, except the closing work's own and, on a close as
    done, one that only reports (`open_item_cards.leave_with`); the work that stopped is added to
    `stopped` for the caller to let go."""
    task = context.task
    now = context.clock().timestamp()
    if task is None or not tasks.owned(context.database, task, now=now):
        return tool_error("Only the active owning task can maintain Open items.")
    if context.authority_guard:
        context.authority_guard()
    try:
        action = args.get("action")
        if action in {"read", "search"}:
            return json.dumps(_read(args, context), ensure_ascii=False)
        if action == "get":
            return json.dumps(_get(args, context), ensure_ascii=False)
        if carries_a_secret(json.dumps(args)):
            return tool_error("Keep credentials out of Open items.")
        return _write(args, context, task.id, now, rep_directed=rep_directed, stopped=stopped)
    except document.SharesASource as shared:
        return tool_error(
            found_first(context.database, shared, now),
            found=[item.id for item, _ in shared.found],
        )
    except document.MadeMeanwhile as meanwhile:
        return tool_error(made_meanwhile(context.database, meanwhile, now))
    except (ValueError, TypeError) as error:
        return tool_error(str(error))


def _read(args: JsonObject, context: ToolContext) -> dict[str, object]:
    result = document.read(
        context.database,
        query=str(args.get("query", "")),
        offset=int(args.get("offset", 0)),
        limit=int(args.get("limit", 50)),
        include_closed=bool(args.get("include_closed", False)),
        source_ref=args.get("source_ref"),
    )
    for found in cast(list[dict[str, object]], result["items"]):
        found["live_cards"] = open_item_cards.live(
            context.database, str(found["id"]), now=context.clock().timestamp()
        )
    if str(args.get("query", "")).strip():
        result["search_note"] = (
            "Candidates match all whitespace-separated query terms across current text, "
            "goal key, people and source references. A zero or bounded result is not "
            "proof of absence: retry a short stable identifier or exact source_ref "
            "without query, and follow next_offset. A shared source alone does not "
            "establish the same obligation."
        )
    return result


def _get(args: JsonObject, context: ToolContext) -> dict[str, object]:
    item = document.get(context.database, str(args.get("id", "")))
    return {
        "item": document.view(item) if item else None,
        "live_cards": (
            open_item_cards.live(context.database, item.id, now=context.clock().timestamp())
            if item
            else []
        ),
        "history": document.history(
            context.database,
            str(args.get("id", "")),
            offset=int(args.get("history_offset", 0)),
            limit=int(args.get("history_limit", 50)),
        ),
        "history_is_bounded": True,
    }


def _write(
    args: JsonObject,
    context: ToolContext,
    task_id: str,
    now: float,
    *,
    rep_directed: bool,
    stopped: list[str] | None,
) -> str:
    """Add, reopen, edit, advance or resolve one item."""
    action = args.get("action")
    values = {
        key: value
        for key, value in args.items()
        if key
        not in {
            "action",
            "id",
            "expected_revision",
            "evidence",
            "resolution",
            "remove_sources",
            "left_on",
            "separate_from",
        }
    }
    before = document.get(context.database, str(args.get("id", "")))
    taken_off = cast(list[list[str]], args.get("remove_sources") or [])
    sources = document.SourceChange(frozenset((s, c, r) for s, c, r in taken_off))
    if values.get("check_at") == "now":
        # The item's check runs at the scheduler's next look.
        values["check_at"] = now
    if action == "add":
        item = document.add(
            context.database,
            values,
            evidence=str(args.get("evidence", "")),
            task_id=task_id,
            now=now,
            atlas_started=not rep_directed,
            separate_from=frozenset(cast(list[str], args.get("separate_from") or [])),
        )
        if item.monitoring != "active" and values.get("monitoring", "active") == "active":
            return json.dumps(
                {
                    "item": document.view(item),
                    "note": (
                        "This outcome's monitoring is "
                        + item.monitoring
                        + " ("
                        + item.inactive_reason
                        + "). It stays pending and only the user resumes it; no new active "
                        "entry was added. Record new evidence on it without resuming "
                        "monitoring, or bring it to the user."
                    ),
                },
                ensure_ascii=False,
            )
    elif action == "reopen":
        item = document.reopen(
            context.database,
            str(args.get("id", "")),
            values,
            evidence=str(args.get("evidence", "")),
            task_id=task_id,
            now=now,
        )
    elif action in {"edit", "advance", "resolve"}:
        revision = args.get("expected_revision")
        if type(revision) is not int:
            return tool_error("Read first and provide expected_revision.")
        item = document.change(
            context.database,
            str(args.get("id", "")),
            revision,
            values,
            evidence=str(args.get("evidence", "")),
            task_id=task_id,
            now=now,
            resolution=cast(str, args.get("resolution")) if action == "resolve" else None,
            stopped=stopped,
            sources=sources,
        )
    else:
        return tool_error("Choose read/search, get, add, edit/advance or resolve.")
    told = _told(before, item, sources.pushed_out, cast(list[str], args.get("left_on") or []))
    return json.dumps(
        {
            "item": document.view(item),
            "version": item.revision,
            "block": open_items_file.block_of(context.database, item.id, now=now, reader=task_id),
            **({"note": told} if told else {}),
        },
        ensure_ascii=False,
    )


def _told(
    before: document.Item | None,
    after: document.Item,
    pushed_out: list[dict[str, str]],
    left_on: list[str],
) -> str:
    """What a write did that its block doesn't show: notes it left off, sources a 31st pushed
    out, and sources still on the item though the write deleted them from its Sources line."""
    told: list[str] = []
    if before is not None and before.notes and not after.notes:
        told.append(
            "This write left the item without notes. They read:\n"
            f"{before.notes}\n"
            "Write them back, rewritten as they stand now, if they still apply."
        )
    if pushed_out:
        told.append(
            f"An item keeps {open_item_sources.MOST} sources, its first and the newest after it, "
            "so these were pushed out: " + "; ".join(_shown(ref) for ref in pushed_out) + "."
        )
    if left_on:
        told.append(
            "Still on the item, though the Sources line you wrote left them off: "
            + "; ".join(left_on)
            + ". Deleting a source from the line doesn't take it off: name each in "
            "remove_sources to take it off."
        )
    return "\n\n".join(told)


register(
    "UpdateOpenItems",
    {
        "description": DESCRIPTION,
        "parameters": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "read",
                        "write",
                        "close",
                        "search_closed",
                        "withdraw_card",
                    ],
                    "description": (
                        "Required. read, write, close, search_closed or withdraw_card."
                    ),
                },
                "block": {
                    "type": "string",
                    "maxLength": 6000,
                    "description": (
                        "For write: the item's whole block, its lines in the order above, then "
                        "its notes."
                    ),
                },
                "old_string": {
                    "type": "string",
                    "maxLength": 6000,
                    "description": (
                        "For write instead of block: text that appears exactly once in the "
                        "item's block as read gives it."
                    ),
                },
                "new_string": {
                    "type": "string",
                    "maxLength": 6000,
                    "description": "For write with old_string: the text to put in its place.",
                },
                "version": {
                    "type": "integer",
                    "description": (
                        "For write of an item that exists: the version its read or your last "
                        "write of it gave."
                    ),
                },
                "separate_from": {
                    "type": "array",
                    "maxItems": 10,
                    "items": {"type": "string", "maxLength": 100},
                    "description": (
                        "For write of a new item: the open items a refused write gave back that "
                        "it is really another thing than, by id."
                    ),
                },
                "remove_sources": {
                    "type": "array",
                    "maxItems": 30,
                    "items": {"type": "string", "maxLength": 900},
                    "description": (
                        "For write: sources to take off the item, each as its block shows it "
                        "(kind · account · id). With the item's id and version and no block, "
                        "the write takes them off and changes nothing else."
                    ),
                },
                "id": {
                    "type": "string",
                    "maxLength": 100,
                    "description": (
                        "For read of one item, write of an item that exists, close and "
                        "withdraw_card: the item's id."
                    ),
                },
                "why": {
                    "type": "string",
                    "maxLength": 120,
                    "description": ("For close: done, not needed, dropped, or merged into <id>."),
                },
                "query": {
                    "type": "string",
                    "maxLength": 200,
                    "description": "For search_closed: words to find a closed item by.",
                },
                "evidence": {
                    "type": "string",
                    "maxLength": 2000,
                    "description": (
                        "Required for write and close: what shows the change, in a sentence."
                    ),
                },
                "card": {
                    "type": "string",
                    "maxLength": 100,
                    "description": (
                        "For withdraw_card: the live card's id, or a waiting draft's approval_id."
                    ),
                },
                "reason": {
                    "type": "string",
                    "maxLength": 500,
                    "description": (
                        "For withdraw_card: why its ask is done or no "
                        "longer applies, in the user's terms."
                    ),
                },
            },
            "required": ["action"],
        },
    },
    open_items,
    namespace="atlas",
    step=("check", "pending work"),
    effects=Effects(only_reads=lambda args: args.get("action") in _READS, open_items=named_items),
    # A change to its Open items (GLOSSARY: Open items) only keeps Atlas's records.
    in_a_run=InARun(keeps_records=lambda args: args.get("action") not in _READS),
)
