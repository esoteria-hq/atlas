"""What may count on a routine the user is ending or pausing: the open Open items and the Rolodex
pages whose words name the routine or, for a one-off, the time and day it was to run, matched in
code with no model call (ESO-526: a deal's item and its people's pages kept "the user's 9am call
with Sarah" after the reminder to call her was deleted, and Atlas told the user about the call the
next day). A recurring routine is matched by its name alone: its hour is no reminder of a meeting
that shares it."""

import re
import sqlite3
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from atlas.store import open_items, rolodex_mentions, routines
from atlas.store.rolodex_page_index import IndexedPage

# The most of each the reply names, so a common time never floods the model's context.
LISTED = 20
# The lines of each the reply quotes, and how much of a line.
_LINES = 3
_LINE_CHARS = 300
# What the model is told to do about each item and page the reply names, by whether the routine
# is gone or only paused.
_WRITE_EACH = (
    " These open items and Rolodex pages may count on it; each comes with its lines that mention "
    "it. In this turn, change every one that counts on it so it says {state} (never that a call "
    "or meeting is set): an item with UpdateOpenItems, moving its Next check or saying why it "
    "stays, and a page with UpdateRolodex (edit), or LeaveRolodexNote where this run may not "
    "change the Rolodex. A page left as it is goes on telling the user the old plan."
)
DELETED = _WRITE_EACH.format(state="there is no reminder any more")
PAUSED = _WRITE_EACH.format(state="the reminder is paused and prompts nothing until resumed")


def mentions(routine: routines.Routine) -> re.Pattern[str] | None:
    """What a record that counts on `routine` would say: its name, and for a one-off the time of
    its run on its own clock (9am, 9.00, 09:00, at 9) and its day (27 Nov, Nov 27th, 2026-11-27)."""
    name = routine.name.strip()
    patterns = [rf"(?<!\w){re.escape(name)}(?!\w)"] if name else []
    if routine.schedule is None and routine.next_at is not None:
        local = datetime.fromtimestamp(routine.next_at, UTC).astimezone(ZoneInfo(routine.timezone))
        patterns += [_time_of(local), _day_of(local)]
    return re.compile("|".join(patterns), re.IGNORECASE) if patterns else None


def items_mentioning(
    database: sqlite3.Connection, pattern: re.Pattern[str]
) -> list[tuple[open_items.Item, list[str]]]:
    """The first `LISTED` open items, oldest first, whose heading, Done when, Next check reason or
    notes `pattern` finds, each with its lines that it finds."""
    found = [
        (item, _lines_mentioning(text, pattern))
        for item in open_items.open_now(database)
        if pattern.search(
            text := "\n".join((item.text, item.done_when, item.check_reason, item.notes))
        )
    ]
    return found[:LISTED]


def pages_mentioning(pattern: re.Pattern[str]) -> list[tuple[IndexedPage, list[str]]]:
    """The first `LISTED` Rolodex pages, by name, whose text `pattern` finds, each with its lines
    that it finds; it reads every page, so call it off the event loop."""
    return [
        (page, _lines_mentioning(text, pattern))
        for page, text in rolodex_mentions.mentioning(pattern, LISTED)
    ]


def _lines_mentioning(text: str, pattern: re.Pattern[str]) -> list[str]:
    """The first few lines of `text` that `pattern` finds, each trimmed, so the model sees what to
    change without reading the whole record."""
    found = [line.strip()[:_LINE_CHARS] for line in text.splitlines() if pattern.search(line)]
    return found[:_LINES]


def _day_of(local: datetime) -> str:
    """The day as people write it: 27 Nov, 27th of November, Nov 27, Sept 9th or 2026-11-27."""
    names = [f"{local:%b}", f"{local:%B}", *(["Sept"] if local.month == 9 else [])]
    day, month = rf"(?<!\d)0?{local.day}(?:st|nd|rd|th)?", rf"\b(?:{'|'.join(names)})\b\.?"
    return rf"{day}\s+(?:of\s+)?{month}|{month}\s+{day}(?!\d)|{local:%Y-%m-%d}"


def _time_of(local: datetime) -> str:
    """The clock time as people write it: 9am, 9.30 pm, 09:00, 21:30 or at 9, never the same
    digits at another hour or half of the day, nor a price ($9.00)."""
    hour, minutes = local.hour % 12 or 12, f"{local.minute:02d}"
    half, other = ("a", "p") if local.hour < 12 else ("p", "a")
    shown_minutes = "(?:[:.]00)?" if minutes == "00" else f"[:.]{minutes}"
    not_after = r"(?<![\d:.$])"
    other_half = rf"(?!\s*{other}\.?m\b)"
    twelve = rf"{not_after}0?{hour}{shown_minutes}\s*{half}\.?m\b"
    twenty_four = rf"{not_after}0?{local.hour}[:.]{minutes}(?!\d){other_half}"
    at = rf"\bat\s+{hour}\b(?![:.]?\d){other_half}" if minutes == "00" else None
    return "|".join(part for part in (twelve, twenty_four, at) if part)
