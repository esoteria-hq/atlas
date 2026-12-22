"""When each of Atlas's own briefs runs, as Routines says it: written from the user's settings for
it (`brief.settings`), so the row and the brief loop agree."""

import sqlite3

from atlas import config
from atlas.store import brief_notes

_OUTSIDE = "meetings with someone outside your company"
_BEFORE: dict[config.BriefLead, str] = {
    "15_minutes": "15 minutes",
    "30_minutes": "30 minutes",
    "60_minutes": "An hour",
}


def _clock_words(time: str) -> str:
    """ "06:00" as the app says it: "6 am", with its minutes only when it has some, and "midnight"
    (desktop/src/shared/clock-words.ts)."""
    hour, minute = (int(part) for part in time.split(":"))
    if not hour and not minute:
        return "midnight"
    minutes = f":{minute:02d}" if minute else ""
    return f"{hour % 12 or 12}{minutes} {'am' if hour < 12 else 'pm'}"


def built_in_cadence(database: sqlite3.Connection, routine_id: str) -> str | None:
    """The built-in brief's cadence words; None for any other routine."""
    if routine_id == "brief:morning":
        zone = config.rep_timezone() or "timezone needed"
        return f"Every day at {_clock_words(config.brief_morning_time())} ({zone})"
    if routine_id == "brief:pre":
        outside_only = brief_notes.meetings(database, "pre") == "external"
        lead = config.brief_pre_lead()
        if lead == "day_before":
            rest = "other outside meetings" if outside_only else "the rest"
            return f"The day before a first outside meeting, an hour before {rest}"
        return f"{_BEFORE[lead]} before {_OUTSIDE if outside_only else 'each meeting'}"
    if routine_id == "brief:post":
        if brief_notes.meetings(database, "post") == "external":
            return "When the transcript of a meeting with someone outside your company is ready"
        return "When the transcript is ready"
    return None
