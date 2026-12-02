"""What a brief was written from (`.scratch/documents/spec.md`): what its run opened, read off the
answers its finished steps kept, each named the way the user knows it (an email's subject, a
meeting's title and time, a Rolodex page's name) and never by an id, a path or the model's words. A
search's hits were skimmed, not read, so they aren't sources; nor is a Rolodex source note, which
notes an email or meeting rather than being one; a step that didn't finish read nothing."""

import sqlite3
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime, tzinfo
from typing import Any, cast

from atlas.store import read_names, rolodex_pages
from atlas.store.rolodex_top_block import is_page_path
from atlas.tool_names import current_name

# Most of a run's steps read, oldest first.
_MOST_STEPS = 400


@dataclass(frozen=True)
class Source:
    title: str
    detail: str = ""


def of_task(database: sqlite3.Connection, task_id: str, zone: tzinfo | None) -> list[Source]:
    """Every source the work rooted where `task_id` is opened, in the order it opened them, each
    once."""
    found: dict[str, Source] = {}
    for tool, answer in read_names.steps_read(
        database, task_id, newest_first=False, most=_MOST_STEPS
    ):
        # A step stored before its tool was renamed reads as the tool now.
        read = _READS.get(current_name(tool))
        if read is None or not isinstance(answer, dict):
            continue
        for key, source in read(cast(dict[str, Any], answer), database, zone):
            if source.title.strip():
                found.setdefault(f"{tool}:{key}", source)
    return list(found.values())


type _Read = Callable[
    [dict[str, Any], sqlite3.Connection, tzinfo | None], Iterator[tuple[str, Source]]
]


def _thread(
    answer: dict[str, Any], _: sqlite3.Connection, __: tzinfo | None
) -> Iterator[tuple[str, Source]]:
    first = next(_each(answer.get("messages")), dict[str, Any]())
    sender = first.get("from", "")
    yield str(answer.get("thread_id", "")), Source(_words(answer.get("subject")), _words(sender))


def _meetings(
    answer: dict[str, Any], _: sqlite3.Connection, zone: tzinfo | None
) -> Iterator[tuple[str, Source]]:
    for event in _each(answer.get("events")):
        yield (
            str(event.get("event_id", "")),
            Source(
                _words(event.get("title")),
                _when(event.get("start"), bool(event.get("all_day")), zone),
            ),
        )


def _page(
    answer: dict[str, Any], _: sqlite3.Connection, __: tzinfo | None
) -> Iterator[tuple[str, Source]]:
    """A Rolodex page read: its name, and a person's company by name."""
    path = str(answer.get("path", ""))
    page = rolodex_pages.indexed(path) if is_page_path(path) else None
    if page is None:
        return
    company = page.top.get("company")
    works_at = rolodex_pages.indexed(f"{company}.md") if isinstance(company, str) else None
    yield path, Source(page.name, works_at.name if works_at else "")


def _slack(
    answer: dict[str, Any], _: sqlite3.Connection, __: tzinfo | None
) -> Iterator[tuple[str, Source]]:
    channel = _words(answer.get("channel"))
    if channel:
        yield channel, Source(f"#{channel.removeprefix('#')}", _words(answer.get("workspace")))


_READS: dict[str, _Read] = {
    "ReadEmailThread": _thread,
    "ListCalendarEvents": _meetings,
    "ReadRolodexFile": _page,
    "ReadSlackConversation": _slack,
}


def _each(value: object) -> Iterator[dict[str, Any]]:
    if isinstance(value, list):
        for one in cast(list[object], value):
            if isinstance(one, dict):
                yield cast(dict[str, Any], one)


def _words(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _when(start: object, all_day: bool, zone: tzinfo | None) -> str:
    """A meeting's start as the rep reads it: "Fri 9 Oct, 2:30 pm", or its day when all-day."""
    if not isinstance(start, str) or not start:
        return ""
    try:
        moment = datetime.fromisoformat(start)
    except ValueError:
        return ""
    if moment.tzinfo and zone:
        moment = moment.astimezone(zone)
    day = f"{moment:%a} {moment.day} {moment:%b}"
    if all_day:
        return day
    hour = moment.hour % 12 or 12
    return f"{day}, {hour}:{moment:%M} {'am' if moment.hour < 12 else 'pm'}"
