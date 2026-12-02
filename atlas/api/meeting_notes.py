"""Whether the user's Meeting-notes app has notes of a meeting Atlas didn't record, so its write-up
can start from them: a connected hosted preset whose `meeting_notes` names a tool listing the
meetings it holds notes of (Granola's `search_meetings` or `list_meetings`), switched on and with
that tool selected. The answer is read into one entry per meeting, as Granola writes them
(`<meeting title="…" date="Oct 9, 2026 1:00 PM GMT+2">` with its `<known_participants>`) or as
JSON objects with a title and a time (`meeting_at`, `date`, `start`); text that is neither holds
no entry. A meeting has notes there when exactly one entry carries its whole title at its time
(within the meeting, or on its day when the entry gives no time) with none of its other guests
missing, and that entry fits no other meeting of that title; when it fits more, which notes are
whose is unsure and nothing is written from them. The answer is read as data and never shown to
a model."""

import html
import json
import re
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone, tzinfo
from typing import Any, Literal, cast

from jsonschema import Draft202012Validator

from atlas.api.contracts.meetings import Meeting
from atlas.connections import custom_mcp as live
from atlas.hosted_mcp_catalog import NotesListing, enabled, presets
from atlas.integrations import mcp
from atlas.integrations.providers import Providers
from atlas.store import custom_mcp
from atlas.store.custom_mcp import SavedMcp

type Found = Literal["notes", "none", "unsure"]

# How early before its meeting an entry's time may be: Granola dates a note by its calendar
# event, or by when the user started it when it has none, which may be a little before the call.
EARLY = timedelta(minutes=30)
_EMAIL = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")
_ELEMENT = re.compile(r"<meeting((?:\s+[\w:.-]+\s*=\s*\"[^\"]*\")*)\s*(/?)>", re.IGNORECASE)
_ATTRIBUTE = re.compile(r"([\w:.-]+)\s*=\s*\"([^\"]*)\"")
_PEOPLE = re.compile(
    r"<(known_participants|participants|attendees)\b[^>]*>(.*?)</\1>", re.IGNORECASE | re.DOTALL
)
# Granola's dates: "Oct 9, 2026 1:00 PM", maybe with its zone ("GMT+2", "UTC", "CST").
_WRITTEN = re.compile(
    r"(?P<month>[A-Za-z]{3,9})\.? (?P<day>\d{1,2}),? (?P<year>\d{4})"
    r"(?:,? (?:at )?(?P<hour>\d{1,2}):(?P<minute>\d{2})(?::(?P<second>\d{2}))?"
    r" ?(?P<half>[AaPp]\.?[Mm]\.?)?)?"
    r"(?: (?P<zone>.+))?"
)
_OFFSET = re.compile(r"(?:GMT|UTC|UT|Z)?(?P<sign>[+-])(?P<hours>\d{1,2})(?::?(?P<minutes>\d{2}))?")
_MONTHS = {
    name: number
    for number, names in enumerate(
        (
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        ),
        start=1,
    )
    for name in names
}
# A day to check a listing tool's arguments with: only their shape is checked.
_ANY_DAY = date(2026, 1, 1)
_TIME_KEYS = ("meeting_at", "date", "start", "start_time", "started_at")
_PEOPLE_KEYS = ("known_participants", "participants", "attendees")


@dataclass(frozen=True)
class NotesApp:
    """A connected Meeting-notes app: its catalog id (`app` in SearchAppActions), its name, the
    tool listing what it has notes of and how it is asked."""

    app: str
    name: str
    listing: NotesListing
    connection: SavedMcp


@dataclass(frozen=True)
class Entry:
    """One meeting the app has notes of: its title as written, when it was (a time, naive when
    the app gave no zone, or only a day) and the addresses of who was there, lowercase."""

    title: str
    when: datetime | date
    people: frozenset[str]


def connected(database: sqlite3.Connection) -> list[NotesApp]:
    """Each connected Meeting-notes app Atlas may read: switched on, signed in, and one of its
    listing tools selected and callable with its arguments (the first such, in catalog order)."""
    listing = {p.id: p for p in presets() if p.meeting_notes and enabled(p)}
    found: list[NotesApp] = []
    for saved in custom_mcp.listing(database):
        preset = listing.get(saved.preset_id or "")
        if preset is None or saved.state != "connected":
            continue
        tools = {t["name"]: t for t in saved.tools if t["enabled"]}
        for way in preset.meeting_notes:
            tool = tools.get(way.tool)
            asked = arguments(way, _ANY_DAY, _ANY_DAY)
            if tool and Draft202012Validator(tool["input_schema"]).is_valid(asked):  # pyright: ignore[reportUnknownMemberType] - jsonschema leaves is_valid's arguments untyped
                found.append(NotesApp(preset.id, preset.name, way, saved))
                break
    return found


def arguments(listing: NotesListing, first: date, last: date) -> dict[str, str]:
    """The listing tool's arguments for meetings that started from `first` to `last`."""
    days = {"{first_day}": first.isoformat(), "{last_day}": last.isoformat()}
    return {name: days.get(value, value) for name, value in listing.arguments.items()}


async def listed(
    database: sqlite3.Connection,
    providers: Providers,
    notes: NotesApp,
    now: float,
    first: date,
    last: date,
) -> dict[str, Any]:
    """What the app lists of the user's meetings that started from `first` to `last` (UTC days).
    Raises as `mcp.call_tool` does, and ValueError when the connection needs the user (signed
    out, changed)."""
    token = await live.token(database, providers, notes.connection, now)
    return await mcp.call_tool(
        providers.custom_http,
        notes.connection.url,
        token,
        notes.listing.tool,
        arguments(notes.listing, first, last),
        server=notes.connection.name,
        strict=True,
    )


def find(
    entries: Sequence[Entry],
    meeting: Meeting,
    calendar: Sequence[Meeting],
    own: frozenset[str],
    zone: tzinfo | None,
) -> Found:
    """Whether the app has notes of `meeting`: `notes` when exactly one entry fits it and that
    entry fits no other meeting of the same title in `calendar`; `unsure` when one entry fits
    several meetings or several entries fit it; else `none`. `own` are the user's addresses, left
    out when guests are compared; `zone` is the user's, which a time written with no zone is in."""
    title = _plain(meeting.title)
    rivals = [
        m
        for m in calendar
        if m.id != meeting.id and _plain(m.title) == title and not (m.declined or m.all_day)
    ]
    mine = [e for e in entries if _plain(e.title) == title and _fits(e, meeting, own, zone)]
    if not mine:
        return "none"
    if len(mine) > 1 or any(_fits(e, r, own, zone) for e in mine for r in rivals):
        return "unsure"
    return "notes"


def entries(answer: object) -> list[Entry]:
    """Each meeting `answer` lists: Granola's `<meeting>` elements in its text, or JSON objects
    with a title and a time, at any depth; nothing from text that is neither."""
    found: list[Entry] = []
    if isinstance(answer, str):
        loaded = _json(answer)
        if loaded is not None:
            return entries(loaded)
        for match in _ELEMENT.finditer(answer):
            fields = {k.lower(): html.unescape(v) for k, v in _ATTRIBUTE.findall(match.group(1))}
            body = "" if match.group(2) else answer[match.end() :].split("</meeting>", 1)[0]
            people = " ".join(html.unescape(p) for _, p in _PEOPLE.findall(body))
            entry = _entry(fields.get("title"), _first_time(fields), people)
            if entry:
                found.append(entry)
    elif isinstance(answer, dict):
        fields = cast(dict[str, Any], answer)
        people = " ".join(json.dumps(fields.get(k, "")) for k in _PEOPLE_KEYS)
        entry = _entry(fields.get("title"), _first_time(fields), people)
        if entry:
            found.append(entry)
        for value in fields.values():
            found.extend(entries(value))
    elif isinstance(answer, list):
        for value in cast(list[Any], answer):
            found.extend(entries(value))
    return found


def moment(text: str) -> datetime | date | None:
    """A time as Granola or ISO 8601 writes it: aware when it names its zone as UTC or an offset,
    naive when it names none or a zone by its letters ("CST"), a date when it gives no time."""
    text = " ".join(text.split())
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return date.fromisoformat(text)
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        pass
    written = _WRITTEN.fullmatch(text)
    month = _MONTHS.get((written.group("month") if written else "").lower())
    if written is None or month is None:
        return None
    day = date(int(written.group("year")), month, int(written.group("day")))
    if written.group("hour") is None:
        return day
    hour = int(written.group("hour")) % 12 if written.group("half") else int(written.group("hour"))
    if (written.group("half") or "").lower().startswith("p"):
        hour += 12
    at = datetime(
        day.year,
        day.month,
        day.day,
        hour,
        int(written.group("minute")),
        int(written.group("second") or 0),
    )
    return at.replace(tzinfo=_zone(written.group("zone") or ""))


def _zone(written: str) -> tzinfo | None:
    if written.upper() in {"UTC", "GMT", "UT", "Z"}:
        return UTC
    offset = _OFFSET.fullmatch(written.upper())
    if offset is None:
        return None
    sign = -1 if offset.group("sign") == "-" else 1
    hours, minutes = int(offset.group("hours")), int(offset.group("minutes") or 0)
    return timezone(sign * timedelta(hours=hours, minutes=minutes))


def _json(text: str) -> object:
    if not text.lstrip().startswith(("{", "[")):
        return None
    try:
        return json.loads(text)
    except ValueError:
        return None


def _first_time(fields: dict[str, Any]) -> datetime | date | None:
    for key in _TIME_KEYS:
        value = fields.get(key)
        if isinstance(value, str) and (found := moment(value)) is not None:
            return found
    return None


def _entry(title: object, when: datetime | date | None, people: str) -> Entry | None:
    if not isinstance(title, str) or not title.strip() or when is None:
        return None
    return Entry(title, when, frozenset(a.lower() for a in _EMAIL.findall(people)))


def _plain(title: str) -> str:
    return " ".join(title.split()).casefold()


def _fits(entry: Entry, meeting: Meeting, own: frozenset[str], zone: tzinfo | None) -> bool:
    """The entry is at the meeting's time (from `EARLY` before it starts to its end; a day alone,
    the meeting's day where it was held) and, when both name guests besides the user, shares
    one."""
    if isinstance(entry.when, datetime):
        at = entry.when
        if at.tzinfo is None:
            at = at.replace(tzinfo=zone or meeting.start.tzinfo)
        timed = meeting.start - EARLY <= at <= meeting.end
    else:
        timed = entry.when == meeting.start.date()
    theirs = entry.people - own
    guests = {a.lower() for a in meeting.attendees} - own
    return timed and (not theirs or not guests or bool(theirs & guests))
