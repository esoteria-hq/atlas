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
    notes: str = ""


@dataclass
class SourceChange:
    """What a write does to an item's sources beyond its Sources line: the ones it takes off
    (source, account, id), and the ones a 31st pushed out (`change` fills them in)."""

    taken_off: frozenset[tuple[str, str, str]] = frozenset()
    pushed_out: list[dict[str, str]] = field(default_factory=list[dict[str, str]])


class SharesASource(ValueError):
    """Raised by `add` when work Atlas started itself would add a second item beside these open
    ones, each with the sources of the new item it cites, oldest first."""

    def __init__(self, found: list[tuple[Item, list[dict[str, str]]]]) -> None:
        super().__init__("An open item already cites a source of this one; write onto it.")
        self.found = found


class MadeMeanwhile(ValueError):
    """Raised by `add` when work Atlas started itself would add an item while other work made or
    changed these open ones since it started, oldest first."""

    def __init__(self, found: list[Item]) -> None:
        super().__init__("Other work made or changed an open item since this work started.")
        self.found = found


_COLUMNS = ",".join(Item.__dataclass_fields__)
_CITES = (
    "EXISTS(SELECT 1 FROM json_each(sources_json) s WHERE "
    "json_extract(s.value,'$.source')=? AND json_extract(s.value,'$.connection_id')=? "
    "AND json_extract(s.value,'$.resource')=?)"
)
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
NOTES_CHARS = 2000


# Values decoded from their JSON, so a stored "\u00e9" matches "é" and the JSON's keys match none.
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
    """Every open item, oldest first."""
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
    """The open outcome for this goal, added when new; a replay of a resolved goal gets the
    archived outcome back. For work Atlas started itself, a paused or stopped outcome sharing the
    goal or a source comes back unchanged; an open item citing one of its sources raises
    `SharesASource` unless `separate_from` names it, and one other work made or changed since this
    work started raises `MadeMeanwhile`."""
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
        if atlas_started and (handed := open_item_sources.handed_back_from(database, task_id)):
            separate_from = separate_from | handed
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
    open_items_file.write(database, now=now)
    _sync_embedding(database, item, now)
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
    """The item changed to `values`; with `resolution` it closes and its cards leave with it in the
    same transaction, the work it stopped added to `stopped` for the caller to let go. The sources
    a 31st pushed out are added to `sources`."""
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
            # A set, so a list from the model raises TypeError, which the tool reports.
            if resolution not in frozenset(OPEN_ITEMS.group("closed")):
                raise ValueError("Choose fulfilled, dropped or not_applicable.")
            candidate["status"], candidate["check_at"] = resolution, None

        _validate(
            candidate,
            now,
            evidence=evidence,
            check_at_unchanged="check_at" not in values
            and candidate.get("check_at") == old.check_at,
        )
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
    open_items_file.write(database, now=now)
    _sync_embedding(database, item, now)
    return item


def reopen(
    database: sqlite3.Connection,
    identifier: str,
    values: dict[str, Any],
    *,
    evidence: str,
    task_id: str,
    now: float,
    expected_revision: int | None = None,
    sources: SourceChange | None = None,
) -> Item:
    """A closed item open again as it was, with `values` changed; its id and history stay."""
    if set(values) - _FIELDS:
        raise ValueError(
            "Only current outcome fields can change; identity and creation stay fixed."
        )
    sources = sources or SourceChange()
    with transaction(database):
        old = get(database, identifier)
        if old is None or old.status == "open":
            raise ValueError(
                "Only a closed item can be reopened; read the item by its id for how it is now."
            )
        if expected_revision is not None and old.revision != expected_revision:
            raise ValueError("This item changed; read its current revision before editing.")
        candidate = {**view(old), **values, "status": "open"}
        observed = [
            ref
            for ref in open_item_sources.observed(database, task_id)
            if (ref["source"], ref["connection_id"], ref["resource"]) not in sources.taken_off
        ]
        offered = [*candidate.get("source_refs", []), *observed]
        candidate["source_refs"] = open_item_sources.normalize(offered)
        sources.pushed_out[:] = open_item_sources.pushed_out(offered)
        if database.execute(
            "SELECT 1 FROM open_items WHERE goal_key=? AND status='open' AND id!=?",
            (old.goal_key, identifier),
        ).fetchone():
            raise ValueError("This item is open again under another block; edit that one.")
        _validate(
            candidate,
            now,
            evidence=evidence,
            check_at_unchanged="check_at" not in values
            and candidate.get("check_at") == old.check_at,
        )
        where = "WHERE id=? AND revision=?" if expected_revision is not None else "WHERE id=?"
        params: tuple[Any, ...] = (
            candidate["text"],
            candidate["done_when"],
            candidate.get("next", ""),
            candidate["waiting_on"],
            candidate["check_at"],
            json.dumps(candidate["people"]),
            candidate["monitoring"],
            candidate["inactive_reason"],
            json.dumps(candidate["source_refs"]),
            candidate.get("deadline"),
            candidate.get("check_reason", ""),
            candidate.get("notes", ""),
            now,
            identifier,
            *((expected_revision,) if expected_revision is not None else ()),
        )
        cursor = database.execute(
            "UPDATE open_items SET text=?,done_when=?,next=?,waiting_on=?,check_at=?,people_json=?,"
            "status='open',monitoring=?,inactive_reason=?,sources_json=?,deadline=?,check_reason=?,"
            f"notes=?,revision=revision+1,updated_at=? {where}",
            params,
        )
        if cursor.rowcount == 0:
            raise ValueError("This item changed; read its current revision before editing.")
        item = get(database, identifier)
        assert item is not None
        _record(database, item, evidence, task_id, now, before=old)
    open_items_file.write(database, now=now)
    _sync_embedding(database, item, now)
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
    """Open outcomes the user paused or stopped that cite one of these exact sources, oldest
    first."""
    found: dict[str, Item] = {}
    for ref in refs:
        for row in database.execute(
            f"SELECT {_COLUMNS} FROM open_items WHERE status='open' AND monitoring!='active' "
            f"AND {_CITES} ORDER BY created_at,id LIMIT ?",
            (ref["source"], ref["connection_id"], ref["resource"], limit),
        ):
            found.setdefault(row[0], Item(*row))
    return sorted(found.values(), key=lambda item: (item.created_at, item.id))[:limit]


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
    from atlas.store import tasks

    task = tasks.find(database, task_id)
    if task is None:
        return []
    root = tasks.root(database, task)
    since = open_item_sources.meanwhile_since(database, root.id, root.created_at)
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
        (since,),
    ).fetchall():
        item = Item(*row)
        if item.id in seen:
            continue
        authors = database.execute(
            "SELECT task_id FROM open_item_history WHERE item_id=? AND at>?",
            (item.id, since),
        ).fetchall()
        if any(_root_of(database, str(author or "")) != root.id for (author,) in authors):
            found.append(item)
    return found


def _root_of(database: sqlite3.Connection, task_id: str) -> str:
    from atlas.store import tasks

    task = tasks.find(database, task_id) if task_id else None
    return tasks.root(database, task).id if task else ""


def citing_change(database: sqlite3.Connection, change: observations.Observation) -> Item | None:
    """The oldest open item citing the change's own source exactly; None while none does."""
    found = all_citing_change(database, change)
    return found[0] if found else None


def all_citing_change(database: sqlite3.Connection, change: observations.Observation) -> list[Item]:
    """Every open item citing the change's own source exactly, oldest first."""
    refs = open_item_sources.of_change(
        change.source, change.connection_id, change.resource, change.version, change.context
    )
    found = [item for item, _ in _citing(database, refs, refs).values()]
    return sorted(found, key=lambda item: (item.created_at, item.id))


def _citing(
    database: sqlite3.Connection, refs: list[dict[str, str]], observed: list[dict[str, str]]
) -> dict[str, tuple[Item, list[dict[str, str]]]]:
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
    from atlas.store import financial_refresh

    if item.origin_task_id and _facts(item) != (_facts(before) if before else None):
        financial_refresh.for_task(database, item.origin_task_id)
    _text(evidence, "evidence", 2000)
    database.execute(
        "INSERT INTO open_item_history VALUES(?,?,?,?,?,?)",
        (item.id, item.revision, now, evidence, json.dumps(view(item)), task),
    )


def _facts(item: Item) -> dict[str, Any]:
    """Atlas's own bookkeeping is no fact, so it reruns no money check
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


def _validate(
    values: dict[str, Any],
    now: float,
    *,
    evidence: str | None = None,
    check_at_unchanged: bool = False,
) -> None:
    open_item_sources.normalize(values.get("source_refs", []))
    problems = [_text_problem(values.get(name), name, 1000) for name in ("text", "done_when")]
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
    # A set, so a list from the model raises TypeError, which the tool reports.
    if monitoring not in frozenset(OPEN_ITEM_MONITORING.states):
        problems.append("Choose active, paused or stopped monitoring.")
    if values.get("check_at") is not None:
        problems.append(
            _time_problem(
                values.get("check_at"),
                now,
                active=(
                    not check_at_unchanged
                    and values.get("status", "open") == "open"
                    and monitoring == "active"
                ),
            )
        )
    if monitoring in OPEN_ITEM_MONITORING.group("inactive"):
        problems.append(_text_problem(values.get("inactive_reason"), "inactive_reason", 500))
    if evidence is not None:
        problems.append(_text_problem(evidence, "evidence", 2000))
    if found := [problem for problem in problems if problem]:
        raise ValueError(" ".join(found))


def _sync_embedding(database: sqlite3.Connection, item: Item, now: float) -> None:
    from atlas.store import open_item_search

    open_item_search.sync_embedding(database, item, now=now)


def forget_all(database: sqlite3.Connection) -> None:
    """Forget every Open item and everything kept with it; the caller deletes the check routines
    first (`open_item_checks.check_routines`)."""
    with transaction(database):
        for table in (
            "failed_yeses",
            "open_item_context_updates",
            "open_item_context_sources",
            "observation_handbacks",
            "open_item_steps",
            "open_item_attempts",
            "open_item_embeddings",
            "open_item_watch_health",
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
