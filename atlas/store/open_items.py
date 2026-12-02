"One private working document of pending outcomes, with fenced edits and retained evidence."

import json
import math
import sqlite3
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal, cast

from atlas.store import observations, open_item_sources, open_items_file, promise_observations
from atlas.store.db import transaction
from atlas.store.lifecycles import OPEN_ITEM_MONITORING, OPEN_ITEMS

# Whose job the item's next step is: the user's, someone else's, Atlas's (only work the user asked
# Atlas to do), or nobody's (waiting for a date or an event).
type Owner = Literal["user", "them", "atlas", "none"]
OWNERS: tuple[Owner, ...] = ("user", "them", "atlas", "none")


@dataclass(frozen=True)
class Item:
    id: str
    goal_key: str
    text: str
    done_when: str
    next: str
    waiting_on: str
    check_at: float | None
    people_json: str
    status: str
    monitoring: str
    inactive_reason: str
    revision: int
    created_at: float
    updated_at: float
    origin_task_id: str | None
    sources_json: str
    deadline: float | None = None
    check_reason: str = ""
    # A short current summary Atlas rewrites, so reading the item alone is enough to carry on.
    notes: str = ""


@dataclass
class SourceChange:
    """What a write does to an item's sources beyond its Sources line: the ones it takes off
    (source, account, id), which the run that writes keeps off though it was started by one, and
    the ones a 31st pushed out (`change` fills them in)."""

    taken_off: frozenset[tuple[str, str, str]] = frozenset()
    pushed_out: list[dict[str, str]] = field(default_factory=list[dict[str, str]])


class SharesASource(ValueError):
    """Work Atlas started itself would add a second item beside these open ones, each with the
    sources of the new item it cites, oldest first (`add`)."""

    def __init__(self, found: list[tuple[Item, list[dict[str, str]]]]) -> None:
        super().__init__("An open item already cites a source of this one; write onto it.")
        self.found = found


class MadeMeanwhile(ValueError):
    """Work Atlas started itself would add an item while other work made or changed these open
    ones since it started, oldest first (`add`): one may be the same thing, which it hasn't seen."""

    def __init__(self, found: list[Item]) -> None:
        super().__init__("Other work made or changed an open item since this work started.")
        self.found = found


_COLUMNS = ",".join(Item.__dataclass_fields__)
# An item cites the exact source (kind, account and id) given as its three parameters.
_CITES = (
    "EXISTS(SELECT 1 FROM json_each(sources_json) s WHERE "
    "json_extract(s.value,'$.source')=? AND json_extract(s.value,'$.connection_id')=? "
    "AND json_extract(s.value,'$.resource')=?)"
)
# The fields an item's facts are (`_facts`).
_FACTS = ("text", "done_when", "next", "waiting_on", "people", "status", "source_refs", "deadline")
_FIELDS = frozenset(
    {
        "text",
        "done_when",
        "next",
        "waiting_on",
        "check_at",
        "people",
        "monitoring",
        "inactive_reason",
        "source_refs",
        "deadline",
        "check_reason",
        "notes",
    }
)
# The longest notes an item keeps (UpdateOpenItems states it).
NOTES_CHARS = 2000


# Each item with the words a query searches: people and source values decoded from their JSON
# (so a stored "\u00e9" matches "é"), never the JSON's own keys ("resource" matches nothing).
_SEARCHED = (
    "(SELECT *,lower(text || ' ' || goal_key || ' ' || "
    "coalesce((SELECT group_concat(value,' ') FROM json_each(people_json)),'') || ' ' || "
    "coalesce((SELECT group_concat(value,' ') FROM json_tree(sources_json) "
    "WHERE type='text'),'')) AS haystack FROM open_items)"
)


def read(
    database: sqlite3.Connection,
    *,
    query: str = "",
    offset: int = 0,
    limit: int = 50,
    include_closed: bool = False,
    source_ref: object = None,
) -> dict[str, object]:
    """Return bounded candidates matching every whitespace term and any exact source filter."""
    if not offset >= 0 or not 1 <= limit <= 50 or len(query) > 200:
        raise ValueError("Use a nonnegative offset, at most 50 items and a bounded query.")
    where = "(? OR status='open')"
    args: tuple[object, ...] = (include_closed or source_ref is not None,)
    for term in dict.fromkeys(query.split()):
        where += " AND instr(haystack,lower(?))"
        args += (term,)
    if source_ref is not None:
        ref = open_item_sources.normalize([source_ref])[0]
        where += " AND " + _CITES
        args += (ref["source"], ref["connection_id"], ref["resource"])
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM {_SEARCHED} WHERE {where} ORDER BY created_at,id LIMIT ? OFFSET ?",
        (*args, limit, offset),
    ).fetchall()
    total = database.execute(f"SELECT count(*) FROM {_SEARCHED} WHERE {where}", args).fetchone()[0]
    return {
        "items": [view(Item(*row)) for row in rows],
        "total": total,
        "next_offset": offset + limit if offset + limit < total else None,
    }


def open_now(database: sqlite3.Connection) -> list[Item]:
    """Every open item, oldest first, as `read` pages them."""
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM open_items WHERE status='open' ORDER BY created_at,id"
    ).fetchall()
    return [Item(*row) for row in rows]


def open_at(database: sqlite3.Connection, at: float) -> list[dict[str, Any]]:
    """Every item open at `at`, oldest first, as its history kept it then (`view`'s shape)."""
    rows = database.execute(
        "SELECT h.snapshot_json FROM open_item_history h WHERE h.at<=? AND h.revision=("
        "SELECT MAX(revision) FROM open_item_history WHERE item_id=h.item_id AND at<=?)",
        (at, at),
    ).fetchall()
    found = [cast(dict[str, Any], json.loads(row[0])) for row in rows]
    return sorted(
        (item for item in found if item.get("status") == "open"),
        key=lambda item: (item.get("created_at", 0), item["id"]),
    )


def get(database: sqlite3.Connection, identifier: str) -> Item | None:
    row = database.execute(
        f"SELECT {_COLUMNS} FROM open_items WHERE id=?", (identifier,)
    ).fetchone()
    return Item(*row) if row else None


def view(item: Item) -> dict[str, Any]:
    result = asdict(item)
    result["people"] = json.loads(result.pop("people_json"))
    result["source_refs"] = json.loads(result.pop("sources_json"))
    return result


def history(
    database: sqlite3.Connection, identifier: str, *, offset: int = 0, limit: int = 50
) -> list[dict[str, object]]:
    if type(offset) is not int or offset < 0 or not 1 <= limit <= 50:
        raise ValueError("Use nonnegative history_offset and at most 50 history entries.")
    return list(
        reversed(
            [
                {
                    "revision": row[0],
                    "at": row[1],
                    "evidence": row[2],
                    "snapshot": json.loads(row[3]),
                }
                for row in database.execute(
                    (
                        "SELECT revision,at,evidence,snapshot_json FROM open_item_history WHERE "
                        "item_id=? ORDER BY revision DESC LIMIT ? OFFSET ?"
                    ),
                    (identifier, limit, offset),
                )
            ]
        )
    )


def touched_by(database: sqlite3.Connection, root_id: str) -> list[str]:
    """The open items the work of the root task `root_id` added or changed, by id."""
    from atlas.store import tasks

    rows = database.execute(
        "SELECT DISTINCT h.item_id,h.task_id FROM open_item_history h JOIN open_items i "
        "ON i.id=h.item_id WHERE i.status='open' AND h.task_id IS NOT NULL AND h.task_id!=''"
    ).fetchall()
    found: list[str] = []
    for item_id, task_id in rows:
        author = tasks.find(database, task_id)
        if author and tasks.root(database, author).id == root_id and item_id not in found:
            found.append(item_id)
    return found


def changed_last_by(database: sqlite3.Connection, identifier: str, root_id: str) -> bool:
    """Whether the item's latest change (its closing, once closed) came from the work of the root
    task `root_id`."""
    from atlas.store import tasks

    row = database.execute(
        "SELECT task_id FROM open_item_history WHERE item_id=? ORDER BY revision DESC LIMIT 1",
        (identifier,),
    ).fetchone()
    author = tasks.find(database, row[0]) if row and row[0] else None
    return bool(author and tasks.root(database, author).id == root_id)


def add(
    database: sqlite3.Connection,
    values: dict[str, Any],
    *,
    evidence: str,
    task_id: str,
    now: float,
    atlas_started: bool = False,
    separate_from: frozenset[str] = frozenset(),
) -> Item:
    """The open outcome for this goal, added when new; a goal resolved before is tracked again
    unless every source given is evidence that resolved outcome already holds (a replay, which
    gets the archived outcome back). For work Atlas started itself (`atlas_started`), an open
    outcome whose monitoring is paused or stopped and that shares the goal or an exact source is
    returned unchanged instead, so new evidence cannot restart work the user paused; and an open
    item citing one of its exact sources raises `SharesASource`, so an item is found before a
    second one is made, unless `separate_from` names it as another thing (`_sharing`); so does
    an open item other work made or changed since this work started, as `MadeMeanwhile`
    (`_made_meanwhile`). A distinct server-observed promise may share its conversation with
    either."""
    goal = _text(values.get("goal_key"), "goal_key", 200)
    if set(values) - _FIELDS - {"goal_key"}:
        raise ValueError("Use only defined outcome fields.")
    observed = open_item_sources.observed(database, task_id)
    values = {
        **values,
        "source_refs": open_item_sources.normalize([*values.get("source_refs", []), *observed]),
    }
    _validate(values, now, evidence=evidence)
    with transaction(database):
        refs = values["source_refs"]
        if atlas_started and (held := _paused_match(database, goal, refs, observed)):
            return held
        old = database.execute(
            f"SELECT {_COLUMNS} FROM open_items WHERE goal_key=? AND status='open'", (goal,)
        ).fetchone()
        if old is None and (replay := _replayed(database, goal, values["source_refs"])):
            return replay
        if old:
            current = Item(*old)
            original = view(current)
            if any(original.get(name) != value for name, value in values.items()):
                raise ValueError(
                    "This goal already exists with different evidence or fields; "
                    "read and edit its current revision."
                )
            return current
        if atlas_started and (found := _sharing(database, refs, task_id, observed, separate_from)):
            raise SharesASource(found)
        if atlas_started and (meanwhile := _made_meanwhile(database, task_id, separate_from)):
            raise MadeMeanwhile(meanwhile)
        identifier = uuid.uuid4().hex
        database.execute(
            (
                "INSERT INTO "
                "open_items(id,goal_key,text,done_when,next,waiting_on,check_at,people_json,"
                "monitoring,inactive_reason,created_at,updated_at,origin_task_id,sources_json,"
                "deadline,check_reason,notes) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
            ),
            (
                identifier,
                goal,
                values["text"],
                values["done_when"],
                values.get("next", ""),
                values["waiting_on"],
                # A paused or stopped outcome may come without a check time at all.
                values.get("check_at"),
                json.dumps(values.get("people", [])),
                values.get("monitoring", "active"),
                values.get("inactive_reason", ""),
                now,
                now,
                task_id,
                json.dumps(values["source_refs"]),
                values.get("deadline"),
                values.get("check_reason", ""),
                values.get("notes", ""),
            ),
        )
        item = get(database, identifier)
        assert item is not None
        _record(database, item, evidence, task_id, now)
    open_items_file.write(database)
    return item


def change(
    database: sqlite3.Connection,
    identifier: str,
    expected_revision: int,
    values: dict[str, Any],
    *,
    evidence: str,
    task_id: str,
    now: float,
    resolution: str | None = None,
    stopped: list[str] | None = None,
    sources: SourceChange | None = None,
) -> Item:
    """The item changed to `values`; with `resolution` it closes, and its cards, shown or still to
    come, leave with it in the same transaction (`open_item_cards.leave_with`), the work it
    stopped added to `stopped` for the caller to let go. The sources the run was started by join
    the item's, except one `sources` takes off; the ones a 31st pushed out are added to
    `sources`."""
    if set(values) - _FIELDS:
        raise ValueError(
            "Only current outcome fields can change; identity and creation stay fixed."
        )
    sources = sources or SourceChange()
    with transaction(database):
        old = get(database, identifier)
        if old is None or old.revision != expected_revision:
            raise ValueError("This item changed; read its current revision before editing.")
        if old.status != "open":
            raise ValueError("This outcome is already resolved; do not silently rewrite it.")
        candidate = {**view(old), **values}
        observed = [
            ref
            for ref in open_item_sources.observed(database, task_id)
            if (ref["source"], ref["connection_id"], ref["resource"]) not in sources.taken_off
        ]
        offered = [*candidate.get("source_refs", []), *observed]
        candidate["source_refs"] = open_item_sources.normalize(offered)
        sources.pushed_out[:] = open_item_sources.pushed_out(offered)
        if resolution:
            # A set, as for `monitoring` in `_validate`.
            if resolution not in frozenset(OPEN_ITEMS.group("closed")):
                raise ValueError("Choose fulfilled, dropped or not_applicable.")
            candidate["status"], candidate["check_at"] = resolution, None

        _validate(candidate, now, evidence=evidence)
        database.execute(
            (
                "UPDATE open_items SET "
                "text=?,done_when=?,next=?,waiting_on=?,check_at=?,people_json=?,status=?,mo"
                "nitoring=?,inactive_reason=?,sources_json=?,deadline=?,check_reason=?,notes=?,"
                "revision=revision+1,updated_at=? "
                "WHERE id=? "
                "AND revision=?"
            ),
            (
                candidate["text"],
                candidate["done_when"],
                candidate["next"],
                candidate["waiting_on"],
                candidate["check_at"],
                json.dumps(candidate["people"]),
                candidate["status"],
                candidate["monitoring"],
                candidate["inactive_reason"],
                json.dumps(candidate["source_refs"]),
                candidate.get("deadline"),
                candidate.get("check_reason", ""),
                candidate.get("notes", ""),
                now,
                identifier,
                expected_revision,
            ),
        )
        item = get(database, identifier)
        assert item is not None
        _record(database, item, evidence, task_id, now, before=old)
        if resolution:
            for ref in candidate["source_refs"]:
                if ref["source"] == "atlas.commitment" and ref["connection_id"] == "local":
                    promise_observations.settle(
                        database, ref["resource"], resolution, evidence, now
                    )
            from atlas.store import open_item_cards

            left = open_item_cards.leave_with(database, identifier, task_id, now)
            if stopped is not None:
                stopped.extend(left)
    open_items_file.write(database)
    return item


def reopen(
    database: sqlite3.Connection,
    identifier: str,
    values: dict[str, Any],
    *,
    evidence: str,
    task_id: str,
    now: float,
) -> Item:
    """A closed item open again as it was, with `values` changed: real new news about something
    that was over (a reverted PR, a deal back). Its id and history stay."""
    if set(values) - _FIELDS:
        raise ValueError(
            "Only current outcome fields can change; identity and creation stay fixed."
        )
    with transaction(database):
        old = get(database, identifier)
        if old is None or old.status == "open":
            raise ValueError(
                "Only a closed item can be reopened; read the item by its id for how it is now."
            )
        candidate = {**view(old), **values, "status": "open"}
        if database.execute(
            "SELECT 1 FROM open_items WHERE goal_key=? AND status='open' AND id!=?",
            (old.goal_key, identifier),
        ).fetchone():
            raise ValueError("This item is open again under another block; edit that one.")
        _validate(candidate, now, evidence=evidence)
        database.execute(
            "UPDATE open_items SET text=?,done_when=?,waiting_on=?,check_at=?,people_json=?,"
            "status='open',monitoring=?,inactive_reason=?,deadline=?,check_reason=?,notes=?,"
            "revision=revision+1,updated_at=? WHERE id=?",
            (
                candidate["text"],
                candidate["done_when"],
                candidate["waiting_on"],
                candidate["check_at"],
                json.dumps(candidate["people"]),
                candidate["monitoring"],
                candidate["inactive_reason"],
                candidate.get("deadline"),
                candidate.get("check_reason", ""),
                candidate.get("notes", ""),
                now,
                identifier,
            ),
        )
        item = get(database, identifier)
        assert item is not None
        _record(database, item, evidence, task_id, now, before=old)
    open_items_file.write(database)
    return item


def _replayed(database: sqlite3.Connection, goal: str, refs: list[dict[str, str]]) -> Item | None:
    if not refs:
        return None
    for row in database.execute(
        f"SELECT {_COLUMNS} FROM open_items WHERE goal_key=? AND status!='open' "
        "ORDER BY updated_at DESC,id",
        (goal,),
    ):
        resolved = Item(*row)
        sources: list[dict[str, str]] = json.loads(resolved.sources_json)
        for (snapshot,) in database.execute(
            "SELECT snapshot_json FROM open_item_history WHERE item_id=?", (resolved.id,)
        ):
            sources.extend(json.loads(snapshot).get("source_refs", []))
        if all(ref in sources for ref in refs):
            return resolved
    return None


def paused_sharing(
    database: sqlite3.Connection, refs: list[dict[str, str]], *, limit: int = 5
) -> list[Item]:
    """Open outcomes the rep paused or stopped that cite one of these exact sources, oldest
    first: what new evidence on that source must not restart."""
    found: dict[str, Item] = {}
    for ref in refs:
        for row in database.execute(
            f"SELECT {_COLUMNS} FROM open_items WHERE status='open' AND monitoring!='active' "
            f"AND {_CITES} ORDER BY created_at,id LIMIT ?",
            (ref["source"], ref["connection_id"], ref["resource"], limit),
        ):
            found.setdefault(row[0], Item(*row))
    return sorted(found.values(), key=lambda item: (item.created_at, item.id))[:limit]


def cited_resources(database: sqlite3.Connection, connection_id: str, prefix: str) -> list[str]:
    """The resources open outcomes cite on this connection that start with `prefix`, most
    recently updated first, at most 100: targets to read, never authority to read them."""
    rows = database.execute(
        "SELECT DISTINCT json_extract(ref.value,'$.resource') FROM open_items AS item, "
        "json_each(item.sources_json) AS ref WHERE item.status='open' "
        "AND json_extract(ref.value,'$.connection_id')=? "
        "AND json_extract(ref.value,'$.resource') LIKE ? ORDER BY item.updated_at DESC LIMIT 100",
        (connection_id, prefix + "%"),
    ).fetchall()
    return [cast(str, row[0]) for row in rows if isinstance(row[0], str)]


def _paused_match(
    database: sqlite3.Connection,
    goal: str,
    refs: list[dict[str, str]],
    observed: list[dict[str, str]],
) -> Item | None:
    paused = f"SELECT {_COLUMNS} FROM open_items WHERE status='open' AND monitoring!='active' "
    row = database.execute(paused + "AND goal_key=?", (goal,)).fetchone()
    if row:
        return Item(*row)
    for ref in refs:
        for row in database.execute(
            paused + f"AND {_CITES} ORDER BY created_at,id",
            (ref["source"], ref["connection_id"], ref["resource"]),
        ):
            held = Item(*row)
            if not _distinct_observed_promise(held, observed):
                return held
    return None


def _sharing(
    database: sqlite3.Connection,
    refs: list[dict[str, str]],
    task_id: str,
    observed: list[dict[str, str]],
    separate_from: frozenset[str],
) -> list[tuple[Item, list[dict[str, str]]]]:
    """The open items citing one of `refs` exactly (kind, account and id), each with the ones it
    cites, oldest first: what work Atlas started itself writes onto instead of adding a second
    item. People never match, and neither does a source naming a whole account or Mac (a
    Connection assessment's start, `observations.WHOLE_CONNECTION`), which is about no one thing.
    Left out: an item `separate_from` names, one the run already wrote (it has found it), and one
    a distinct observed promise shares a conversation with."""
    from atlas.store import tasks

    found = {
        identifier: pair
        for identifier, pair in _citing(database, refs, observed).items()
        if identifier not in separate_from
    }
    task = tasks.find(database, task_id) if found else None
    written = set(touched_by(database, tasks.root(database, task).id)) if task else set[str]()
    shared = [pair for identifier, pair in found.items() if identifier not in written]
    return sorted(shared, key=lambda pair: (pair[0].created_at, pair[0].id))


def _made_meanwhile(
    database: sqlite3.Connection, task_id: str, separate_from: frozenset[str]
) -> list[Item]:
    """The open items work other than the root task of `task_id` made or changed since that root
    started, oldest first: two changes about one deal seconds apart each find no item when their
    runs start, so the one adding second sees the other's first. Left out: an item
    `separate_from` names, and one this work wrote or reached (it has seen it)."""
    from atlas.store import tasks

    task = tasks.find(database, task_id)
    if task is None:
        return []
    root = tasks.root(database, task)
    seen = {
        str(item)
        for (item,) in database.execute(
            "SELECT item_id FROM open_item_touches WHERE task_id=?", (root.id,)
        )
    }
    seen |= set(touched_by(database, root.id)) | separate_from
    found: list[Item] = []
    for row in database.execute(
        f"SELECT {_COLUMNS} FROM open_items WHERE status='open' AND id IN "
        "(SELECT item_id FROM open_item_history WHERE at>?) ORDER BY created_at,id",
        (root.created_at,),
    ).fetchall():
        item = Item(*row)
        if item.id in seen:
            continue
        authors = database.execute(
            "SELECT task_id FROM open_item_history WHERE item_id=? AND at>?",
            (item.id, root.created_at),
        ).fetchall()
        if any(_root_of(database, str(author or "")) != root.id for (author,) in authors):
            found.append(item)
    return found


def _root_of(database: sqlite3.Connection, task_id: str) -> str:
    from atlas.store import tasks

    task = tasks.find(database, task_id) if task_id else None
    return tasks.root(database, task).id if task else ""


def citing(database: sqlite3.Connection, refs: list[dict[str, str]]) -> Item | None:
    """The oldest open item citing one of `refs` exactly, as `_sharing` matches them: the item a
    change about one of those sources belongs to before its run starts
    (docs/adr/2026-11-15-one-run-per-open-item.md). None when no open item cites one."""
    found = [item for item, _ in _citing(database, refs, refs).values()]
    return min(found, key=lambda item: (item.created_at, item.id)) if found else None


def citing_change(database: sqlite3.Connection, change: observations.Observation) -> Item | None:
    """The oldest open item citing the change's own source exactly, as `citing` matches it; None
    while none does."""
    found = all_citing_change(database, change)
    return found[0] if found else None


def all_citing_change(database: sqlite3.Connection, change: observations.Observation) -> list[Item]:
    """Every open item citing the change's own source exactly (its email thread, document or
    record, `open_item_sources.of_change`), oldest first."""
    refs = open_item_sources.of_change(
        change.source, change.connection_id, change.resource, change.version, change.context
    )
    found = [item for item, _ in _citing(database, refs, refs).values()]
    return sorted(found, key=lambda item: (item.created_at, item.id))


def _citing(
    database: sqlite3.Connection, refs: list[dict[str, str]], observed: list[dict[str, str]]
) -> dict[str, tuple[Item, list[dict[str, str]]]]:
    """The open items citing one of `refs` exactly, each with the ones it cites: never by a source
    naming a whole account or Mac, nor one a distinct observed promise shares a conversation
    with."""
    found: dict[str, tuple[Item, list[dict[str, str]]]] = {}
    for ref in refs:
        if ref["source"] in observations.WHOLE_CONNECTION:
            continue
        for row in database.execute(
            f"SELECT {_COLUMNS} FROM open_items WHERE status='open' AND {_CITES} "
            "ORDER BY created_at,id",
            (ref["source"], ref["connection_id"], ref["resource"]),
        ):
            item = Item(*row)
            if not _distinct_observed_promise(item, observed):
                found.setdefault(item.id, (item, []))[1].append(ref)
    return found


def _distinct_observed_promise(item: Item, observed: list[dict[str, str]]) -> bool:
    prior = {
        ref["resource"]
        for ref in json.loads(item.sources_json)
        if ref["source"] == promise_observations.SOURCE and ref["connection_id"] == "local"
    }
    current = {
        ref["resource"]
        for ref in observed
        if ref["source"] == promise_observations.SOURCE and ref["connection_id"] == "local"
    }
    return bool(prior and current and prior.isdisjoint(current))


def _record(
    database: sqlite3.Connection,
    item: Item,
    evidence: str,
    task: str,
    now: float,
    before: Item | None = None,
) -> None:
    """Keep the item's history entry; when its facts changed since `before` (closing or
    reopening it changes its status; None: it is new), the card of the work that opened it checks
    its money again."""
    from atlas.store import financial_refresh

    if item.origin_task_id and _facts(item) != (_facts(before) if before else None):
        financial_refresh.for_task(database, item.origin_task_id)
    _text(evidence, "evidence", 2000)
    database.execute(
        "INSERT INTO open_item_history VALUES(?,?,?,?,?,?)",
        (item.id, item.revision, now, evidence, json.dumps(view(item)), task),
    )


def _facts(item: Item) -> dict[str, Any]:
    """What the item says about the work, as its block reads it. When and why Atlas looks next,
    and whether it follows the item at all, are Atlas's own bookkeeping: a check that found
    nothing new, or one that failed and tries again, changes only those, and no money with them
    (docs/adr/2026-11-04-money-checks-rerun-only-on-a-real-change.md)."""
    found = view(item)
    return {name: found[name] for name in _FACTS}


def _text(value: object, name: str, limit: int) -> str:
    if problem := _text_problem(value, name, limit):
        raise ValueError(problem)
    return cast(str, value)


def _text_problem(value: object, name: str, limit: int) -> str | None:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        return f"Provide nonempty {name}, at most {limit} characters."
    return None


def _time_problem(value: object, now: float, *, active: bool) -> str | None:
    if value is None and not active:
        return None
    guidance = (
        "Provide check_at as a Unix timestamp in seconds, not milliseconds, within the "
        'supported calendar range, or "now"; an actively monitored outcome requires a time that '
        "hasn't passed."
    )
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return guidance
    try:
        if not math.isfinite(value) or active and value < now:
            return guidance
        datetime.fromtimestamp(value, UTC)
    except (OverflowError, OSError, ValueError):
        return guidance
    return None


def _validate(values: dict[str, Any], now: float, *, evidence: str | None = None) -> None:
    """Every problem with the fields at once, so one corrected call can succeed: live
    2026-10-23 a chat retried an add five times, each refusal naming the next missing field."""
    open_item_sources.normalize(values.get("source_refs", []))
    problems = [_text_problem(values.get(name), name, 1000) for name in ("text", "done_when")]
    # The next step is optional: OPEN_ITEMS.md carries Next check with its reason instead.
    if not isinstance(values.get("next", ""), str) or len(values.get("next", "")) > 1000:
        problems.append("Provide next as text, at most 1000 characters.")
    deadline = values.get("deadline")
    if deadline is not None and _time_problem(deadline, now, active=False):
        problems.append("Provide deadline as a Unix timestamp in seconds, or none.")
    reason = values.get("check_reason", "")
    if not isinstance(reason, str) or len(reason) > 300:
        problems.append("Provide check_reason as text, at most 300 characters.")
    notes = values.get("notes", "")
    if not isinstance(notes, str) or len(notes) > NOTES_CHARS:
        problems.append(f"Provide notes as text, at most {NOTES_CHARS:,} characters.")
    if values.get("waiting_on") not in OWNERS:
        problems.append("waiting_on is user, them, atlas or none.")
    people: object = values.get("people", [])
    if (
        not isinstance(people, list)
        or len(cast(list[object], people)) > 30
        or any(
            not isinstance(person, str) or len(person) > 200
            for person in cast(list[object], people)
        )
    ):
        problems.append("Provide at most 30 bounded people references.")
    monitoring = values.get("monitoring", "active")
    # A set: a value that can't be in one (a list from the model) raises TypeError, which the
    # tool reports.
    if monitoring not in frozenset(OPEN_ITEM_MONITORING.states):
        problems.append("Choose active, paused or stopped monitoring.")
    # An active item may wait for news with no check; a check it has must not have passed.
    if values.get("check_at") is not None:
        problems.append(
            _time_problem(
                values.get("check_at"),
                now,
                active=values.get("status", "open") == "open" and monitoring == "active",
            )
        )
    if monitoring in OPEN_ITEM_MONITORING.group("inactive"):
        problems.append(_text_problem(values.get("inactive_reason"), "inactive_reason", 500))
    if evidence is not None:
        problems.append(_text_problem(evidence, "evidence", 2000))
    if found := [problem for problem in problems if problem]:
        raise ValueError(" ".join(found))


def forget_all(database: sqlite3.Connection) -> None:
    """Forget every Open item, open or resolved, with its history, its check, its ties to the
    routines made for it, its sources' coverage and the yeses that failed on its cards
    (`failed_yeses`): the user's Forget everything. The check
    routines themselves are the caller's to delete first (`open_item_checks.check_routines`)."""
    with transaction(database):
        for table in (
            "failed_yeses",
            "open_item_notes",
            "open_item_touches",
            "open_item_checks",
            "open_item_routines",
            "open_item_coverage",
            "open_item_reconciliations",
            "open_item_history",
            "open_items",
        ):
            database.execute(f"DELETE FROM {table}")
    open_items_file.write(database)
