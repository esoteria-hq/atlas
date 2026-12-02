"""A watch that ends is its Open item: news about it (mail, a message, a calendar or CRM change)
wakes Atlas on the item by itself, and its Next check is its timer, so no routine repeats it.
Beside the item, a routine on a repeating schedule or an app's events repeats it when its saved
fields make it a watch: it waits on an app's news (an event, or a watched mailbox), it ends (an
end date, or a "Finished when:" line), or its schedule looks more than once a day, and it is
about that item: it names it by id, or its words name the item. A report (set times, once a day
or less, never ending) is saved beside the item whatever it is about, the item's own deal
included, and so is a watch of something else. That holds whichever of the two a run saves
first: `UpdateRoutine` refuses the watch once the run holds the item, and `UpdateOpenItems`
refuses opening the item while a watch of it the same run saved is on. GitHub's events, a
watched page, feed or Hacker News item and a one-off reach no item by themselves, so a routine
for them stays (docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md)."""

import json
import re
from collections.abc import Collection
from typing import Any, cast

from croniter import croniter

from atlas.api.routine_edits import finished_when
from atlas.store import open_item_routines, open_items, routines, tasks
from atlas.tools.registry import JsonObject, ToolContext

_ONLY_A_ROUTINE_SEES = frozenset({"page", "feed", "hacker_news", "web"})
# Words in an item's text that say when, never what: they name no item.
_TIMES = frozenset(
    {
        *("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"),
        *("today", "tomorrow", "january", "february", "march", "april", "may", "june"),
        *("july", "august", "september", "october", "november", "december"),
    }
)
_NEWS_BRINGS = (
    "News about it (mail, a message, a calendar or CRM change) wakes Atlas on that item by "
    "itself, and its Next check is its timer, so a routine that repeats or waits on that news "
    "beside it would do the same work twice."
)
_ROUTINE_REFUSED = (
    "Nothing was saved: this watch is the Open item “{text}” ({id}). "
    + _NEWS_BRINGS
    + " Keep the watch on the item: its Sources cite what it watches, its Next check says when "
    "to look if no news comes, and it closes when the watched thing ends. A routine serves an "
    "item only for what no news brings it: GitHub's events on a pull request, a watched page or "
    "feed, or a one-off look at a set time."
)
_ITEM_REFUSED = (
    "Nothing was written: this run saved the routine “{name}” (id {id}), which watches what this "
    "Open item would. "
    + _NEWS_BRINGS
    + " Delete the routine with UpdateRoutine, then write the item, its Next check saying when "
    "to look if no news comes."
)


def is_a_watch(kind: str, watches: Collection[str], cron: str | None, ends: bool) -> bool:
    """Whether a routine with this trigger kind, these watches, this cron and an end or none
    does what an Open item's news and Next check do: on a schedule or an app's events, watching
    nothing only a routine sees, it waits on an app's news, ends, or looks more than once a
    day."""
    if kind not in {"schedule", "event"} or _ONLY_A_ROUTINE_SEES.intersection(watches):
        return False
    news = kind == "event" or "mail" in watches
    return news or ends or (bool(cron) and _more_than_once_a_day(str(cron)))


def names(title: str, routine: str) -> bool:
    """Whether a routine's words (`routine`) name the Open item titled `title`: they carry one of
    its numbers, or, when it has none, one of its proper names past its first word, days and
    months left out."""
    words = re.findall(r"\w+", title)
    numbers = {word.lower() for word in words if any(c.isdigit() for c in word)}
    proper = {
        word.lower()
        for word in words[1:]
        if word[0].isupper() and not word.isupper() and word.lower() not in _TIMES
    }
    said = {word.lower() for word in re.findall(r"\w+", routine)}
    return bool((numbers or proper) & said)


def _more_than_once_a_day(cron: str) -> bool:
    """Whether the cron's day holds more than one run; False for one no cron can be, which the
    save itself then refuses."""
    try:
        minutes, hours = croniter.expand(cron)[0][:2]
    except ValueError:
        return False
    return len(minutes) > 1 or len(hours) > 1 or "*" in minutes or "*" in hours


def refused_routine(args: JsonObject, context: ToolContext) -> str | None:
    """Why `UpdateRoutine` saves no new routine, as written (`args`), or None: it is a watch of
    the Open item it serves, the one it names by id, or the one this check is for or this run
    opened or changed when its words name that item."""
    kind = "schedule" if args.get("schedule") else "event" if args.get("event") else ""
    written = cast(list[dict[str, Any]], args.get("watches") or [])
    watches = [str(watch.get("kind")) for watch in written]
    ends = bool(args.get("ends_at") or finished_when(str(args.get("instruction") or "")))
    if not is_a_watch(kind, watches, cast(str | None, args.get("schedule")), ends):
        return None
    assert context.task is not None
    named = args.get("open_item_id")
    try:
        tied = open_item_routines.tied_item(
            context.database, context.task, str(named) if named else None
        )
    except ValueError:
        return None
    item = open_items.get(context.database, tied) if tied else None
    if item is None:
        return None
    words = " ".join(str(args.get(key) or "") for key in ("name", "description", "instruction"))
    if not named and not names(item.text, words):
        return None
    return _ROUTINE_REFUSED.format(text=item.text, id=item.id)


def refused_item(operation: JsonObject, context: ToolContext) -> str | None:
    """Why `UpdateOpenItems` opens no item, or None: this run opened no other item, and a watch
    it saved, still on, names the one it would open."""
    if operation.get("action") != "add" or context.task is None:
        return None
    database = context.database
    root = tasks.root(database, context.task)
    if open_items.touched_by(database, root.id):
        return None
    for (routine_id,) in database.execute(
        "SELECT routine_id FROM routine_cards WHERE session_id=? AND shown_at>=? ORDER BY shown_at",
        (context.session_id, root.created_at),
    ).fetchall():
        routine = routines.find(database, routine_id)
        if routine is None or routine.deleted or not routine.enabled:
            continue
        trigger = cast(dict[str, Any], json.loads(routine.trigger_json or "{}"))
        saved = cast(list[dict[str, Any]], trigger.get("watches") or [])
        watches = [str(watch.get("kind")) for watch in saved]
        ends = routine.ends_at is not None or bool(finished_when(routine.instruction))
        words = " ".join([routine.name, routine.description or "", routine.instruction])
        if is_a_watch(str(trigger.get("kind") or ""), watches, routine.schedule, ends) and names(
            str(operation.get("text") or ""), words
        ):
            return _ITEM_REFUSED.format(name=routine.name, id=routine.id)
    return None
