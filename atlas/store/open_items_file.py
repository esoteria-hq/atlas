"""The Open items as Atlas reads and edits them: one fixed block per item, its lines and then its
notes (docs/adr/2026-11-11-open-items-are-records-read-one-at-a-time.md)."""

import json
import os
import re
import secrets
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo
from typing import TYPE_CHECKING, Any

from atlas import config, paths
from atlas.store.lifecycles import OPEN_ITEM_MONITORING

if TYPE_CHECKING:
    from atlas.store.execution_cards import Card

type _Cards = Callable[[str], list[Card]]

_MOVES = {"user": "user", "them": "them", "atlas": "atlas", "nobody": "none"}
_MOVE_WORDS = {value: word for word, value in _MOVES.items()}
_CLOSED = {"fulfilled": "done", "not_applicable": "not needed", "dropped": "dropped"}
WRITTEN = ("Done when", "Deadline", "People", "Whose move", "Tracking", "Next check")
KEPT = (
    "Opened",
    "Live card",
    "Decisions asked",
    "Already told",
    "Work so far",
    "Steps",
    "Attempts",
    "Attention",
    "Closed",
)
SOURCES = "Sources"
SOURCE_PARTS = " · "
OWN = "atlas"
_HEADING = re.compile(r"^## (?P<text>.+?)(?: \(id:\s*(?P<id>[0-9a-z-]*)\s*\))?\s*$")
HEADING_CHARS = 120
# A Next check due at once: the tool that writes the block resolves it to its own clock's now.
DUE_NOW = "now"
REASON_CHARS = 300
_LINE = re.compile(r"^- (?P<name>[A-Za-z ]+?): ?(?P<value>.*)$")
_ROW = (
    "id,text,done_when,waiting_on,check_at,people_json,status,monitoring,inactive_reason,"
    "created_at,updated_at,deadline,check_reason,sources_json,notes"
)
_WHEN = "%Y-%m-%d %H:%M"
_DAY = "%Y-%m-%d"


@dataclass(frozen=True)
class Document:
    open_text: str
    closed_text: str


@dataclass(frozen=True)
class Block:
    """One block of OPEN_ITEMS.md as Atlas wrote it; `item_id` is None for a new item."""

    item_id: str | None
    values: dict[str, Any]


def render(database: sqlite3.Connection, *, now: float) -> Document:
    """Both files as they read at `now`: a Finding that faded off Home by then is no item's Live
    card."""
    return _document(database, lambda item_id: _live_cards(database, item_id, now), now=now)


def stored(database: sqlite3.Connection) -> Document:
    """Both files as stored, with no clock read: the copy on disk."""
    return _document(database, lambda item_id: _shown_cards(database, item_id), now=None)


@dataclass(frozen=True)
class _BlockContext:
    zone: tzinfo
    cards: _Cards
    closed: bool = False
    reader: str | None = None
    now: float | None = None


def _document(database: sqlite3.Connection, cards: _Cards, *, now: float | None) -> Document:
    zone = _zone()
    rows = database.execute(f"SELECT {_ROW} FROM open_items ORDER BY created_at,id").fetchall()
    open_ctx = _BlockContext(zone, cards, now=now)
    closed_ctx = _BlockContext(zone, cards, closed=True, now=now)
    opened = [_block(database, row, open_ctx) for row in rows if row[6] == "open"]
    closed = [_block(database, row, closed_ctx) for row in rows if row[6] != "open"]
    header = f"<!-- Times are in {getattr(zone, 'key', 'UTC')}. -->\n"
    open_text = "# Open items\n" + header + "".join("\n" + block for block in opened)
    closed_text = "# Closed items\n" + header + "".join("\n" + block for block in closed)
    return Document(open_text, closed_text)


def block_of(
    database: sqlite3.Connection, item_id: str, *, now: float, reader: str | None = None
) -> str | None:
    """One item's block as it reads at `now`, open or closed; None when no item has the id. Its
    Work so far line leaves out the run of the task `reader`, the one reading it."""
    row = database.execute(f"SELECT {_ROW} FROM open_items WHERE id=?", (item_id,)).fetchone()
    if row is None:
        return None
    ctx = _BlockContext(
        _zone(),
        lambda each: _live_cards(database, each, now),
        closed=row[6] != "open",
        reader=reader,
        now=now,
    )
    return _block(database, row, ctx)


def _steps_summary(database: sqlite3.Connection, item_id: str) -> str:
    from atlas.store import open_item_health

    steps = open_item_health.steps_of(database, item_id)
    if not steps:
        return ""
    done = sum(1 for step in steps if step.status == "done")
    blocked = sum(1 for step in steps if step.status == "blocked")
    extra = f", {blocked} blocked" if blocked else ""
    return f"steps: {done}/{len(steps)} done{extra}"


def listed(
    database: sqlite3.Connection, *, now: float, marks: Mapping[str, str] | None = None
) -> str:
    """Every open item as one line, most recently updated first."""
    from atlas.store import open_item_health

    zone = _zone()
    rows = database.execute(
        "SELECT id,text,waiting_on,deadline,check_at,monitoring,updated_at FROM open_items "
        "WHERE status='open' ORDER BY updated_at DESC,id"
    ).fetchall()
    if not rows:
        return "No Open items are open."
    lines = [f"{len(rows)} open items, most recently updated first:"]
    for item_id, text, waiting_on, deadline, check_at, monitoring, updated_at in rows:
        steps = _steps_summary(database, item_id)
        attention = open_item_health.attention_line(
            database,
            item_id,
            deadline=deadline,
            now=now,
            fmt_when=lambda t: _when(t, zone),
        )
        parts = [
            f"- {item_id}: {text}",
            *([marks[item_id]] if marks and item_id in marks else []),
            f"whose move: {_MOVE_WORDS.get(waiting_on, waiting_on)}",
            *([] if deadline is None else [f"deadline: {_when(deadline, zone)}"]),
            f"next check: {_when(check_at, zone) if check_at is not None else 'none'}",
            *([steps] if steps else []),
            *([f"ATTENTION: {attention}"] if attention else []),
            *([] if monitoring == "active" else [f"tracking: {monitoring}"]),
            *(["has a live card"] if _live_cards(database, item_id, now) else []),
            f"updated {_when(updated_at, zone)}",
        ]
        lines.append(" · ".join(parts))
    return "\n".join(lines)


def closed_listed(database: sqlite3.Connection, most: int = 50) -> str:
    """The `most` most recently closed items, one line each."""
    zone = _zone()
    rows = database.execute(
        "SELECT id,text,status,inactive_reason,updated_at FROM open_items WHERE status!='open' "
        "ORDER BY updated_at DESC,id LIMIT ?",
        (most,),
    ).fetchall()
    return (
        "\n".join(
            f"- {item_id}: {text} · closed {_day(updated_at, zone)}, {closed_why(status, reason)}"
            for item_id, text, status, reason, updated_at in rows
        )
        or "No item is closed."
    )


def write(database: sqlite3.Connection, *, now: float | None = None) -> Document:
    """Replace both files on disk, each in one step; when `now` is given, expired cards leave
    Live card."""
    document = render(database, now=now) if now is not None else stored(database)
    for path, text in (
        (paths.open_items_file(), document.open_text),
        (paths.closed_items_file(), document.closed_text),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        staged = path.with_name(f"{path.name}.{secrets.token_hex(8)}.tmp")
        staged.write_text(text, encoding="utf-8")
        os.replace(staged, path)
    return document


def parse(text: str, *, now: float, allow_after_deadline: bool = False) -> Block:
    """One block as Atlas wrote it, checked: ValueError naming every problem at once. Code's own
    lines (`KEPT`) are passed over, whatever they say."""
    lines = text.strip().splitlines()
    heading = _HEADING.match(lines[0].rstrip()) if lines else None
    if heading is None:
        raise ValueError("Start the block with its heading: ## <what it is> (id: <id>).")
    fields: dict[str, str] = {}
    problems: list[str] = []
    body = 1
    for line in lines[1:]:
        found = _LINE.match(line.strip())
        if not line.strip() and fields:
            break
        if line.strip() and (found is None or found["name"] not in (*WRITTEN, *KEPT, SOURCES)):
            break
        if found is not None:
            fields[found["name"]] = found["value"].strip()
        body += 1
    problems += [f"Missing line: {name}." for name in WRITTEN if name not in fields]
    values: dict[str, Any] = {
        "text": heading["text"].strip(),
        "notes": "\n".join(lines[body:]).strip(),
    }
    if len(values["text"]) > HEADING_CHARS:
        problems.append(
            f"The heading is {len(values['text']):,} characters; keep it to {HEADING_CHARS}, what "
            "the item is in a few words, and put the rest in the notes below the lines."
        )
    if all(name in fields for name in WRITTEN):
        problems += _values(fields, values, now, allow_after_deadline=allow_after_deadline)
    if SOURCES in fields:
        problems += _sources(fields[SOURCES], values)
    if problems:
        raise ValueError(" ".join(problems))
    return Block(heading["id"] or None, values)


def _values(
    fields: dict[str, str],
    values: dict[str, Any],
    now: float,
    *,
    allow_after_deadline: bool = False,
) -> list[str]:
    zone, problems = _zone(), list[str]()
    values["done_when"] = fields["Done when"]
    deadline = fields["Deadline"]
    values["deadline"] = None if deadline.lower() == "none" else _moment(deadline, zone)
    if deadline.lower() != "none" and values["deadline"] is None:
        problems.append(f"Deadline is a time ({_WHEN}) or none.")
    people = fields["People"]
    values["people"] = (
        [] if people.lower() == "none" else [p.strip() for p in people.split(",") if p.strip()]
    )
    move = fields["Whose move"].lower()
    if move not in _MOVES:
        problems.append("Whose move is user, them, atlas or nobody.")
    values["waiting_on"] = _MOVES.get(move, move)
    problems += _tracking(fields["Tracking"], values, zone)
    problems += _next_check(fields["Next check"], values, zone, now)
    if allow_after_deadline:
        return problems
    return problems + _after_the_deadline(values, now)


AFTER_THE_DEADLINE = (
    "Next check is after the Deadline, and the move is the user's: set it inside the last hour "
    "before the Deadline, so they hear of it in time."
)


def _after_the_deadline(values: dict[str, Any], now: float) -> list[str]:
    deadline, check = values.get("deadline"), values.get("check_at")
    if values.get("waiting_on") != "user" or deadline is None or not isinstance(check, int | float):
        return []
    return [AFTER_THE_DEADLINE] if now < deadline < check else []


_EMAIL_ALIASES = frozenset({"email", "mail", "gmail", "outlook"})


def _sources(text: str, values: dict[str, Any]) -> list[str]:
    refs: list[dict[str, str]] = []
    ids: list[str] = []
    if text.strip().lower() != "none":
        for entry in (part.strip() for part in text.split(";")):
            if not entry:
                continue
            ref = source_ref(entry)
            if ref is not None and (
                (ref["source"] == "mail.thread" and ref["connection_id"] == OWN)
                or ref["source"].lower() in _EMAIL_ALIASES
            ):
                ids.append(ref["resource"])
            elif ref is not None:
                refs.append(ref)
            elif SOURCE_PARTS.strip() not in entry:
                ids.append(entry)
            else:
                return [SOURCE_FORMS]
    values["source_refs"], values["source_ids"] = refs, ids
    return []


SOURCE_FORMS = (
    "Sources lists each source as the file shows it (kind · account · id, or kind · id for one "
    "Atlas keeps itself, such as rolodex · companies/acme.md), or an email thread by its id, "
    "separated by ;, or none."
)


def source_ref(entry: str) -> dict[str, str] | None:
    """One source as the file shows it, as the item keeps it; a Rolodex page is its path whatever
    account it names. None for anything else."""
    parts = [part.strip() for part in entry.split(SOURCE_PARTS.strip())]
    if len(parts) not in (2, 3) or not all(parts):
        return None
    if parts[0].lower() == "rolodex":
        path = parts[-1] if "/" in parts[-1] else "/".join(parts[1:])
        return {"source": "rolodex", "connection_id": OWN, "resource": path}
    if len(parts) == 2:
        return {"source": parts[0], "connection_id": OWN, "resource": parts[1]}
    return {"source": parts[0], "connection_id": parts[1], "resource": parts[2]}


def shown_source(ref: dict[str, str]) -> str:
    """A source as the file shows it: kind · account · id, or kind · id for one Atlas keeps."""
    parts = [ref["source"], ref["connection_id"], ref["resource"]]
    return SOURCE_PARTS.join(parts[::2] if ref["connection_id"] == OWN else parts)


def _tracking(text: str, values: dict[str, Any], zone: tzinfo) -> list[str]:
    word, _, rest = text.partition(" ")
    word = word.lower().rstrip(",")
    if word == "active":
        values["monitoring"], values["inactive_reason"] = "active", ""
        return []
    if word in OPEN_ITEM_MONITORING.group("inactive"):
        reason = re.sub(r"^\(|\)$", "", rest.strip()).strip()
        values["monitoring"], values["inactive_reason"] = word, reason or f"{word} by the user"
        return []
    return ["Tracking is active, paused (why) or stopped (why)."]


def _next_check(text: str, values: dict[str, Any], zone: tzinfo, now: float) -> list[str]:
    found = re.fullmatch(r"(?P<when>[^(]+?)\s*\((?P<why>.+)\)", text)
    if found is None:
        bare = _moment(text.strip(), zone)
        if bare is not None:
            values["check_reason"] = "scheduled follow-up"
            values["check_at"] = bare if bare > now else DUE_NOW
            return []
        return [f"Next check is a time ({_WHEN}) with its reason in brackets, or none (why)."]
    when, why = found["when"].strip(), found["why"].strip()
    values["check_reason"] = why
    if len(why) > REASON_CHARS:
        return [
            f"Next check's reason is {len(why):,} characters; keep it to {REASON_CHARS}, why to "
            "look then, and put what you found in the notes."
        ]
    if when.lower() == "none":
        values["check_at"] = None
        return []
    moment = None if when.lower() == "now" else _moment(when, zone)
    if moment is None and when.lower() != "now":
        return [
            f"Next check is a time ({_WHEN}) or now, with its reason in brackets, or none (why)."
        ]
    values["check_at"] = moment if moment is not None and moment > now else DUE_NOW
    return []


def _block(database: sqlite3.Connection, row: tuple[Any, ...], ctx: _BlockContext) -> str:
    (
        item_id,
        text,
        done_when,
        waiting_on,
        check_at,
        people_json,
        status,
        monitoring,
        inactive_reason,
        created_at,
        updated_at,
        deadline,
        check_reason,
        sources_json,
        notes,
    ) = row
    people = ", ".join(json.loads(people_json)) or "none"
    tracking = monitoring if monitoring == "active" else f"{monitoring} ({inactive_reason})"
    check = (
        f"{_when(check_at, ctx.zone)} ({check_reason or 'checked again'})"
        if check_at is not None
        else f"none ({check_reason or 'waiting for news'})"
    )
    lines = [
        f"## {text.strip()} (id: {item_id})",
        f"- Done when: {done_when}",
        f"- Deadline: {_when(deadline, ctx.zone) if deadline is not None else 'none'}",
        f"- Opened: {_day(created_at, ctx.zone)}",
        f"- People: {people}",
        f"- Whose move: {_MOVE_WORDS.get(waiting_on, waiting_on)}",
        *([] if ctx.closed else [f"- Tracking: {tracking}", f"- Next check: {check}"]),
        *([f"- {SOURCES}: {sources}"] if (sources := _sources_line(sources_json)) else []),
        *(f"- {name}: {value}" for name, value in _kept(database, item_id, ctx, deadline=deadline)),
    ]
    if ctx.closed:
        lines.append(
            f"- Closed: {_day(updated_at, ctx.zone)}, {closed_why(status, inactive_reason)}"
        )
    if notes:
        lines += ["", notes]
    return "\n".join(lines) + "\n"


def closed_why(status: str, inactive_reason: str) -> str:
    """Why a closed item is over, as its Closed line says it: done, not needed, dropped, or
    merged into <id>."""
    if status == "dropped" and inactive_reason.startswith("merged into"):
        return inactive_reason
    return _CLOSED.get(status, status)


def merged_into(status: str, inactive_reason: str) -> str | None:
    """The id of the item a closed item was merged into; None for any other item."""
    if status != "dropped" or not inactive_reason.startswith("merged into "):
        return None
    return inactive_reason.removeprefix("merged into ").strip() or None


def _sources_line(sources_json: str | None) -> str:
    refs: list[dict[str, str]] = json.loads(sources_json or "[]")
    return "; ".join(shown_source(ref) for ref in refs)


def _kept(
    database: sqlite3.Connection,
    item_id: str,
    ctx: _BlockContext,
    *,
    deadline: float | None,
) -> list[tuple[str, str]]:
    from atlas.store import open_item_health, open_item_notes, open_item_work

    live = ctx.cards(item_id)
    notes = {
        kind: "; ".join(open_item_notes.lines(database, item_id, kind)) or "none"
        for kind in ("asked", "told")
    }
    work = open_item_work.of(database, item_id, reader=ctx.reader)

    def fmt(at: float) -> str:
        return _when(at, ctx.zone)

    live_line = (
        "; ".join(_live_card(database, card.task_id, ctx.zone) for card in live) if live else "none"
    )
    entries: list[tuple[str, str]] = [
        ("Live card", live_line),
        ("Decisions asked", notes["asked"]),
        ("Already told", notes["told"]),
        ("Work so far", work.line(fmt)),
    ]
    if steps := open_item_health.steps_line(database, item_id):
        entries.append(("Steps", steps))
    if attempts := open_item_health.attempts_line(database, item_id, fmt):
        entries.append(("Attempts", attempts))
    if not ctx.closed and (
        attention := open_item_health.attention_line(
            database, item_id, deadline=deadline, now=ctx.now, fmt_when=fmt
        )
    ):
        entries.append(("Attention", attention))
    return entries


def _live_cards(database: sqlite3.Connection, item_id: str, now: float) -> list["Card"]:
    from atlas.store import execution_cards

    return execution_cards.live_cards(database, item_id, now=now)


def _shown_cards(database: sqlite3.Connection, item_id: str) -> list["Card"]:
    from atlas.store import execution_cards

    return execution_cards.shown_cards(database, item_id)


def _live_card(database: sqlite3.Connection, task_id: str, zone: tzinfo) -> str:
    from atlas.store import card_expiry

    expiry = card_expiry.of(database, task_id)
    if expiry is None:
        return task_id
    return f"{task_id} ({expiry.kind}, expires {_when(expiry.at, zone)}: {expiry.why})"


def _zone() -> tzinfo:
    return config.rep_timezone() or UTC


def _when(moment: float, zone: tzinfo) -> str:
    return datetime.fromtimestamp(moment, zone).strftime(_WHEN)


def _day(moment: float, zone: tzinfo) -> str:
    return datetime.fromtimestamp(moment, zone).strftime(_DAY)


def _moment(text: str, zone: tzinfo) -> float | None:
    for shape in (_WHEN, _DAY):
        try:
            return datetime.strptime(text.strip(), shape).replace(tzinfo=zone).timestamp()
        except ValueError:
            continue
    return None
