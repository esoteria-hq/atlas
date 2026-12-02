"""The Open items as Atlas reads and edits them: one fixed block per item, its lines and then its
notes (.scratch/proactivity/spec.md, "OPEN_ITEMS.md and CLOSED_ITEMS.md";
docs/adr/2026-11-11-open-items-are-records-read-one-at-a-time.md). Atlas reads the list as one
line per item (`listed`) and one item as its block (`block_of`); OPEN_ITEMS.md and CLOSED_ITEMS.md
on disk are every block, rendered from the `open_items` table after every store change. Live card,
Decisions asked, Already told and Work so far are code's lines: rendered from records, never taken
from a save."""

import json
import os
import re
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo
from typing import TYPE_CHECKING, Any

from atlas import config, paths
from atlas.store.lifecycles import OPEN_ITEM_MONITORING

if TYPE_CHECKING:
    from atlas.store.execution_cards import Card

# An Open item's cards in front of the user, by its id, newest first: as they stand at a clock
# (`render`), or as stored (`stored`).
type _Cards = Callable[[str], list[Card]]

# How a block's Whose move reads in the file, and the store's value for it.
_MOVES = {"user": "user", "them": "them", "atlas": "atlas", "nobody": "none"}
_MOVE_WORDS = {value: word for word, value in _MOVES.items()}
# How a closed item's reason reads in CLOSED_ITEMS.md, by its status.
_CLOSED = {"fulfilled": "done", "not_applicable": "not needed", "dropped": "dropped"}
# The lines Atlas writes, in order, and the ones code keeps (a closed item's Closed line among
# them, there when its block is copied to reopen it).
WRITTEN = ("Done when", "Deadline", "Opened", "People", "Whose move", "Tracking", "Next check")
KEPT = ("Live card", "Decisions asked", "Already told", "Work so far", "Closed")
# What the item is about, written by Atlas when it can name it: each source as the file shows it
# (kind · account · id, or kind · id for one Atlas keeps itself, a Rolodex page above all), or an
# email thread by its id alone, which the tool resolves from what the run read. Left out, an item
# keeps the sources it has.
SOURCES = "Sources"
SOURCE_PARTS = " · "
# The account of a source Atlas keeps itself, which has none: a Rolodex page, a file it read. The
# file shows such a source as kind · id, the way the model writes it (live run
# 2026-11-17-01-59-13-1892: 11 of 14 chats wrote "rolodex · companies/x.md", were refused, and
# wrote their item with no sources).
OWN = "atlas"
# A new item's heading may end in an empty "(id: )", which is no part of its name.
_HEADING = re.compile(r"^## (?P<text>.+?)(?: \(id:\s*(?P<id>[0-9a-z-]*)\s*\))?\s*$")
# The longest heading and Next check reason a block keeps (UpdateOpenItems states both): the rest
# of what Atlas knows goes in the notes.
HEADING_CHARS = 120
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
    """Both files as text."""

    open_text: str
    closed_text: str


@dataclass(frozen=True)
class Block:
    """One block of OPEN_ITEMS.md as Atlas wrote it: its id (None for a new item) and the store
    values its lines give."""

    item_id: str | None
    values: dict[str, Any]


def render(database: sqlite3.Connection, *, now: float) -> Document:
    """Both files from the store, as they read at `now`: a Finding that faded off Home by then
    is no item's Live card (`execution_cards.live_cards`)."""
    return _document(database, lambda item_id: _live_cards(database, item_id, now))


def stored(database: sqlite3.Connection) -> Document:
    """Both files as stored, with no clock read (`execution_cards.shown_cards`): the copy on disk
    (`write`)."""
    return _document(database, lambda item_id: _shown_cards(database, item_id))


def _document(database: sqlite3.Connection, cards: _Cards) -> Document:
    zone = _zone()
    rows = database.execute(f"SELECT {_ROW} FROM open_items ORDER BY created_at,id").fetchall()
    opened = [_block(database, row, zone, cards) for row in rows if row[6] == "open"]
    closed = [_block(database, row, zone, cards, closed=True) for row in rows if row[6] != "open"]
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
    return _block(
        database,
        row,
        _zone(),
        lambda each: _live_cards(database, each, now),
        closed=row[6] != "open",
        reader=reader,
    )


def listed(
    database: sqlite3.Connection, *, now: float, marks: Mapping[str, str] | None = None
) -> str:
    """Every open item as one line, most recently updated first: its id, heading, what `marks`
    says of it (by id: which chat opened it), whose move, deadline, next check and last change,
    what reading the list costs instead of every block. A Finding that faded off Home by `now` is
    no item's live card."""
    zone = _zone()
    rows = database.execute(
        "SELECT id,text,waiting_on,deadline,check_at,monitoring,updated_at FROM open_items "
        "WHERE status='open' ORDER BY updated_at DESC,id"
    ).fetchall()
    if not rows:
        return "No Open items are open."
    lines = [f"{len(rows)} open items, most recently updated first:"]
    for item_id, text, waiting_on, deadline, check_at, monitoring, updated_at in rows:
        parts = [
            f"- {item_id}: {text}",
            *([marks[item_id]] if marks and item_id in marks else []),
            f"whose move: {_MOVE_WORDS.get(waiting_on, waiting_on)}",
            *([] if deadline is None else [f"deadline: {_when(deadline, zone)}"]),
            f"next check: {_when(check_at, zone) if check_at is not None else 'none'}",
            *([] if monitoring == "active" else [f"tracking: {monitoring}"]),
            *(["has a live card"] if _live_cards(database, item_id, now) else []),
            f"updated {_when(updated_at, zone)}",
        ]
        lines.append(" · ".join(parts))
    return "\n".join(lines)


def closed_listed(database: sqlite3.Connection, most: int = 50) -> str:
    """The `most` most recently closed items, one line each: id, heading, when and why it
    closed."""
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


def write(database: sqlite3.Connection) -> Document:
    """Render both files and replace them on disk, each in one step. The copy on disk is as
    stored, no clock read: a fade comes with no store change to write it again, so what a run
    reads is rendered at its own clock (`render`)."""
    document = stored(database)
    for path, text in (
        (paths.open_items_file(), document.open_text),
        (paths.closed_items_file(), document.closed_text),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        staged = path.with_suffix(".md.tmp")
        staged.write_text(text, encoding="utf-8")
        os.replace(staged, path)
    return document


def parse(text: str, *, now: float) -> Block:
    """One block as Atlas wrote it, checked: ValueError naming every problem at once. Its lines
    run from the heading to the first blank line or line that isn't one of them; everything after
    is its notes, though a notes line starts like one of the lines. Code's own lines (Live card,
    Decisions asked, Already told, Work so far, Closed) are passed over, whatever they say."""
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
        problems += _values(fields, values, now)
    if SOURCES in fields:
        problems += _sources(fields[SOURCES], values)
    if problems:
        raise ValueError(" ".join(problems))
    return Block(heading["id"] or None, values)


def _values(fields: dict[str, str], values: dict[str, Any], now: float) -> list[str]:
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
    return problems + _after_the_deadline(values, now)


# A check after a deadline the user still has to meet lets it pass with nobody told (live run
# 2026-11-17-01-59-13-1892, Tartu: the hold ended at 03:15, and the check moved to 03:20).
# Someone else's reply due by then, or a deadline already past, may be looked at after it.
AFTER_THE_DEADLINE = (
    "Next check is after the Deadline, and the move is the user's: set it inside the last hour "
    "before the Deadline, so they hear of it in time."
)


def _after_the_deadline(values: dict[str, Any], now: float) -> list[str]:
    deadline, check = values.get("deadline"), values.get("check_at")
    if values.get("waiting_on") != "user" or deadline is None or not isinstance(check, int | float):
        return []
    return [AFTER_THE_DEADLINE] if now < deadline < check else []


def _sources(text: str, values: dict[str, Any]) -> list[str]:
    """The Sources line: each source as the file shows it (`source_refs`), or an email thread's id
    alone (`source_ids`, for the tool to resolve)."""
    refs: list[dict[str, str]] = []
    ids: list[str] = []
    if text.strip().lower() != "none":
        for entry in (part.strip() for part in text.split(";")):
            if not entry:
                continue
            ref = source_ref(entry)
            if ref is not None and ref["source"] == "mail.thread" and ref["connection_id"] == OWN:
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
    """One source as the file shows it, as the item keeps it: kind · account · id, or kind · id
    for one Atlas keeps itself (`OWN`). A Rolodex page is its path whatever account it was written
    with ("rolodex · companies · acme.md" is companies/acme.md). None for anything else."""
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
    # Now, or a time already passed, is due at the write itself ("now", which the store turns
    # into its own clock), never a moment the write's check may find just passed.
    values["check_at"] = moment if moment is not None and moment > now else "now"
    return []


def _block(
    database: sqlite3.Connection,
    row: tuple[Any, ...],
    zone: tzinfo,
    cards: _Cards,
    *,
    closed: bool = False,
    reader: str | None = None,
) -> str:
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
        f"{_when(check_at, zone)} ({check_reason or 'checked again'})"
        if check_at is not None
        else f"none ({check_reason or 'waiting for news'})"
    )
    lines = [
        f"## {text.strip()} (id: {item_id})",
        f"- Done when: {done_when}",
        f"- Deadline: {_when(deadline, zone) if deadline is not None else 'none'}",
        f"- Opened: {_day(created_at, zone)}",
        f"- People: {people}",
        f"- Whose move: {_MOVE_WORDS.get(waiting_on, waiting_on)}",
        # A closed item is tracked and checked no more: its Closed line says where it stands.
        *([] if closed else [f"- Tracking: {tracking}", f"- Next check: {check}"]),
        *([f"- {SOURCES}: {sources}"] if (sources := _sources_line(sources_json)) else []),
        *(f"- {name}: {value}" for name, value in _kept(database, item_id, zone, cards, reader)),
    ]
    if closed:
        lines.append(f"- Closed: {_day(updated_at, zone)}, {closed_why(status, inactive_reason)}")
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
    """The item's sources as the file shows them (`shown_source`), separated by ;."""
    refs: list[dict[str, str]] = json.loads(sources_json or "[]")
    return "; ".join(shown_source(ref) for ref in refs)


def _kept(
    database: sqlite3.Connection, item_id: str, zone: tzinfo, cards: _Cards, reader: str | None
) -> list[tuple[str, str]]:
    from atlas.store import open_item_notes, open_item_work

    live = cards(item_id)
    notes = {
        kind: "; ".join(open_item_notes.lines(database, item_id, kind)) or "none"
        for kind in ("asked", "told")
    }
    work = open_item_work.of(database, item_id, reader=reader)
    return [
        ("Live card", _live_card(database, live[0].task_id, zone) if live else "none"),
        ("Decisions asked", notes["asked"]),
        ("Already told", notes["told"]),
        ("Work so far", work.line(lambda at: _when(at, zone))),
    ]


def _live_cards(database: sqlite3.Connection, item_id: str, now: float) -> list["Card"]:
    from atlas.store import execution_cards

    return execution_cards.live_cards(database, item_id, now=now)


def _shown_cards(database: sqlite3.Connection, item_id: str) -> list["Card"]:
    from atlas.store import execution_cards

    return execution_cards.shown_cards(database, item_id)


def _live_card(database: sqlite3.Connection, task_id: str, zone: tzinfo) -> str:
    """The live card by its whole id, the one withdraw_card and joining news take, as every tool
    result names it (Grok Bot's model always gets whole ids: "is now an editable card in the chat
    (id: {id})", ~/code/grok-re/system-prompt/cards/CARD-STATES-AND-RELIABILITY.md:351)."""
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
