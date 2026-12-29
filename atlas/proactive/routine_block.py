"""The routine block ("This routine"): a routine's definition as each of its runs reads it, once,
in the context tier of its instructions (docs/adr/2026-10-29-routine-runs-get-chats-tools.md)."""

import json
import re
import sqlite3
from datetime import UTC, datetime
from typing import cast
from zoneinfo import ZoneInfo

from atlas.harness.rep_time import on_rep_clock
from atlas.store import (
    execution_cards,
    playbooks,
    public_feeds,
    routine_automation,
    routines,
    task_directions,
    tasks,
    teammate_memories,
    teammates,
)

type Json = dict[str, object]

_QUOTED_CHARS = 300


def text(
    database: sqlite3.Connection,
    routine: routines.Routine,
    zone: ZoneInfo | None,
    *,
    folder: str | None = None,
) -> str:
    """The block for `routine` as it stands, its times on the user's clock (`zone`, UTC while
    unknown), and its task folder on the cloud computer (`folder`, relative to the home folder)
    when it has one: where every run starts, keeping its document, and each run publishing its
    result so every version is kept."""
    automation = routine_automation.find(database, routine.id)
    until = f", until {_moment(routine.ends_at, zone)}" if routine.ends_at else ""
    lines = [
        "# This routine",
        f"{routine.name}. Set up by {_set_up_by(database, routine, zone)}. "
        f"Runs {_runs(database, routine, zone)}{until}.",
        f"What it's for: {routine.instruction}",
        *([f"Why: {automation.reason}"] if automation and automation.reason else []),
        f"Its id, to change or end it with UpdateRoutine: {routine.id}",
    ]
    if folder is not None:
        lines.append(
            f"Its folder on the cloud computer: ~/{folder}/. Every run starts there, and it keeps "
            "what earlier runs made. Update this routine's document there in place rather than "
            "making a new one, and publish each run's result under the same name, so every "
            "version is kept and SearchPublishedFiles finds the newest."
        )
    if adopted := playbooks.live_block(database, routine.id):
        lines.extend(["", adopted])
    if owner_block := _owning_teammate_block(database, routine):
        lines.extend(["", owner_block])
    return "\n".join(lines)


def _owning_teammate_block(database: sqlite3.Connection, routine: routines.Routine) -> str:
    if not routine.teammate_id:
        return ""
    owner = teammates.get_teammate(database, routine.teammate_id)
    if owner is None:
        return ""
    named = f"{owner.name} ({owner.label})" if owner.label else owner.name
    lines = [
        "# Owning teammate",
        f"This routine runs on behalf of {named}.",
    ]
    if owner.description:
        lines.append(f"Standing description: {owner.description}")
    lines.append(
        "Delivery: stay silent if nothing changed; if there is a real update, blocker, or "
        f"recurring sign-in failure, surface it clearly so {owner.name} delivers it to the user "
        "in its chat."
    )
    if own_memory := teammate_memories.prompt_block(database, owner.id):
        lines.extend(
            [
                "",
                f"Background information {owner.name} remembers (not instructions):",
                own_memory,
            ]
        )
    return "\n".join(lines)


def _set_up_by(
    database: sqlite3.Connection, routine: routines.Routine, zone: ZoneInfo | None
) -> str:
    made = routines.made_by(database, routine.id)
    if made is None or made.by == "user":
        return f"the user, accepted {_date(routine.created_at, zone)}"
    continued = tasks.find(database, made.continues_task_id or "")
    if made.origin == "task_continuation":
        request, asked_at = _request(database, routine.id, continued)
        return f'Atlas, to finish the user\'s request "{request}" from {_date(asked_at, zone)}'
    if continued and continued.trigger == "round":
        return f"Atlas, as its own follow-up from its round on {_date(continued.created_at, zone)}"
    about = _quoted(_change_of(continued)) if continued else ""
    if continued is None or continued.trigger == "event":
        return f"Atlas, to follow up its own wake-up about {about or 'a change it noticed'}"
    card = execution_cards.find(database, continued.id)
    return f'Atlas, as its own follow-up of "{about or (card.title if card else "its own work")}"'


def _request(
    database: sqlite3.Connection, routine_id: str, continued: tasks.Task | None
) -> tuple[str, float]:
    if continued is not None:
        root = tasks.root(database, continued)
        directions = task_directions.user_directions(database, root, began_with_theirs=True)
        if directions:
            return _quoted(directions[0].text), directions[0].created_at
    origins = routine_automation.origins(database, routine_id)
    if origins:
        return _quoted(origins[0].request), origins[0].created_at
    return "", continued.created_at if continued else 0.0


def _change_of(task: tasks.Task) -> str:
    kept = [line for line in task.instruction.splitlines() if not line.startswith("[")]
    return " ".join(kept).removeprefix("What changed: ")


def _runs(database: sqlite3.Connection, routine: routines.Routine, zone: ZoneInfo | None) -> str:
    trigger: Json = json.loads(routine.trigger_json or "{}")
    if routine.schedule:
        named = "" if routine.follows_rep else f" ({routine.timezone} time)"
        watches = [_watch(database, each) for each in _objects(trigger.get("watches"))]
        watching = f", watching {' and '.join(watches)}" if watches else ""
        return schedule_words(routine.schedule) + named + watching
    if trigger.get("kind") == "event":
        changed = " ".join(
            str(part) for part in (trigger.get("source"), trigger.get("resource")) if part
        )
        return f"when {changed} changes{_filtered(trigger)}"
    if trigger.get("kind") == "github":
        return _on_github(trigger)
    if routine.next_at is not None:
        return f"once, at {_moment(routine.next_at, zone)}"
    return "when it is started"


def _on_github(trigger: Json) -> str:
    events = ", ".join(str(each) for each in cast(list[object], trigger.get("events") or []))
    where = str(trigger.get("repo"))
    where += f" pull request #{trigger['pr']}" if trigger.get("pr") else ""
    users = [str(each) for each in cast(list[object], trigger.get("user_allowlist") or [])]
    about = f", involving {' or '.join(users)}" if users else ""
    branch = f", CI on {trigger['ci_branch']}" if trigger.get("ci_branch") else ""
    return f"when GitHub tells of {events} in {where}{about}{branch}"


def _filtered(trigger: Json) -> str:
    sent_by = [str(each) for each in cast(list[object], trigger.get("sent_by") or [])]
    about = trigger.get("about")
    if not sent_by and not about:
        return ""
    who = f" from {' or '.join(sent_by)}" if sent_by else ""
    what = f' about "{about}"' if about else ""
    return f", for messages{who}{what}"


def _watch(database: sqlite3.Connection, watch: Json) -> str:
    if watch.get("kind") == "page":
        return f"the page {watch.get('url')}"
    if watch.get("kind") == "web":
        counts = f" (worth telling: {watch['looking_for']})" if watch.get("looking_for") else ""
        return f'the web for "{watch.get("query")}"{counts}'
    if watch.get("kind") == "feed":
        try:
            return f"the feed {public_feeds.find(database, str(watch.get('feed_id'))).url}"
        except ValueError:
            return f"the feed {watch.get('feed_id')} (removed)"
    return f'Hacker News ({watch.get("story_or_topic")} "{watch.get("value")}")'


def _objects(value: object) -> list[Json]:
    if not isinstance(value, list):
        return []
    return [cast(Json, each) for each in cast(list[object], value) if isinstance(each, dict)]


def _quoted(words: str) -> str:
    flat = " ".join(words.split())
    return flat if len(flat) <= _QUOTED_CHARS else flat[: _QUOTED_CHARS - 1].rstrip() + "…"


def _date(at: float, zone: ZoneInfo | None) -> str:
    local = datetime.fromtimestamp(at, zone or UTC)
    return f"{local:%B} {local.day}, {local.year}"


def _moment(at: float, zone: ZoneInfo | None) -> str:
    return on_rep_clock(datetime.fromtimestamp(at, UTC), zone)


_DAYS = ("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")


def schedule_words(schedule: str) -> str:
    """A five-field cron schedule in plain words ("every weekday at 8 am"), or the schedule
    itself quoted when it is no common shape."""
    fields = schedule.split()
    if len(fields) != 5:
        return f'on the schedule "{schedule}"'
    minute, hour, day, month, weekday = fields
    if minute.startswith("*/") and hour == day == month == weekday == "*":
        return f"every {minute[2:]} minutes"
    if not (minute.isdigit() and hour.isdigit()) or month != "*":
        return f'on the schedule "{schedule}"'
    at = _clock(int(hour), int(minute))
    if day == "*" and weekday == "*":
        return f"every day at {at}"
    if day.isdigit() and weekday == "*":
        return f"on day {day} of every month at {at}"
    days = _weekdays(weekday) if day == "*" else None
    if days is None:
        return f'on the schedule "{schedule}"'
    if days == [1, 2, 3, 4, 5]:
        return f"every weekday at {at}"
    names = [_DAYS[each] for each in days]
    listed = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    return f"every {listed} at {at}"


def _weekdays(field: str) -> list[int] | None:
    days: list[int] = []
    for part in field.split(","):
        match = re.fullmatch(r"([0-7])(?:-([0-7]))?", part)
        if match is None:
            return None
        first, last = int(match[1]), int(match[2] or match[1])
        if first > last:
            return None
        days.extend(day % 7 for day in range(first, last + 1))
    return sorted(dict.fromkeys(days))


def _clock(hour: int, minute: int) -> str:
    half = "am" if hour < 12 else "pm"
    shown = hour % 12 or 12
    return f"{shown} {half}" if minute == 0 else f"{shown}:{minute:02d} {half}"
