"""Routine suggestions' evidence over what Atlas watches and keeps track of for the user, beyond
the Rolodex and the calendar: the pages of competitors their routines read and no routine watches
now (Marketing's Weekly competitor brief) and the Open items past their deadline (Operations'
Overdue tasks)."""

import datetime
import json
import sqlite3
from typing import cast
from urllib.parse import urlparse

from atlas.store import open_items, rolodex_pages
from atlas.store.rolodex_page_index import IndexedPage
from atlas.store.routine_suggestion_found import Found, counted, listed, subjects_of, user_day

_DAY = 86_400.0
# A competitor is a company whose Rolodex page carries one of these labels: the user's own word,
# as the Rolodex keeps labels.
_COMPETITOR_LABELS = frozenset({"competitor", "competitors"})
# A competitor's page changed lately when a routine's run read it differently from the run before
# within this many days.
_CHANGED_DAYS = 7
# Overdue Open items: fewer than this is a to-do, not work piling up.
_OVERDUE_AT_LEAST = 3


def _bare(host: str) -> str:
    return host.strip().casefold().removeprefix("www.")


def _strings(value: object) -> list[str]:
    return [str(each) for each in cast(list[object], value)] if isinstance(value, list) else []


def _competitor_sites() -> dict[str, IndexedPage]:
    """The company page of each competitor, by each host of its site: the domains and website on
    its Rolodex page."""
    sites: dict[str, IndexedPage] = {}
    for page in rolodex_pages.listed("company"):
        if not {label.casefold() for label in _strings(page.top.get("labels"))} & (
            _COMPETITOR_LABELS
        ):
            continue
        hosts = _strings(page.top.get("domains"))
        if website := str(page.top.get("website") or ""):
            hosts.append(urlparse(website if "//" in website else f"//{website}").hostname or "")
        for host in filter(None, map(_bare, hosts)):
            sites.setdefault(host, page)
    return sites


def _competitor_of(url: str, sites: dict[str, IndexedPage]) -> IndexedPage | None:
    """The competitor whose site holds `url`, on its own host or one beneath it."""
    host = _bare(urlparse(url).hostname or "")
    while host:
        if host in sites:
            return sites[host]
        host = host.partition(".")[2]
    return None


def _page_read(observation: str, url: str, watches: int) -> str | None:
    """What a run read of the page at `url`: its whole snapshot when the routine watches one
    source, else that page's part of it (`routine_monitoring.prepare`)."""
    if watches == 1:
        return observation
    try:
        parts = json.loads(observation)
    except ValueError:
        return None
    part = cast(dict[str, object], parts).get(url) if isinstance(parts, dict) else None
    return part if isinstance(part, str) else None


# Each run of a routine still watching a page that read its sources, from the last before `since`
# on, in order: what changed since is a run that read differently from the one before it.
_WATCH_RUNS = (
    "SELECT c.routine_id, c.definition_json, p.observation, c.scheduled_at"
    " FROM execution_cards c JOIN routine_progress p ON p.task_id = c.task_id"
    " JOIN routines r ON r.id = c.routine_id"
    " WHERE r.deleted = 0 AND r.trigger_json LIKE '%\"page\"%' AND p.observation IS NOT NULL"
    " AND c.scheduled_at >= COALESCE((SELECT MAX(b.scheduled_at) FROM execution_cards b"
    " JOIN routine_progress q ON q.task_id = b.task_id WHERE b.routine_id = c.routine_id"
    " AND q.observation IS NOT NULL AND b.scheduled_at < ?), ?)"
    " ORDER BY c.scheduled_at, c.task_id"
)


def _watches(trigger: object) -> list[object]:
    """What a routine's trigger watches."""
    watches = cast(dict[str, object], trigger).get("watches") if isinstance(trigger, dict) else None
    return cast(list[object], watches) if isinstance(watches, list) else []


def _page_urls(watches: list[object]) -> list[str]:
    """The address of each page among `watches`."""
    return [
        str(fields.get("url"))
        for watch in watches
        if isinstance(watch, dict)
        and (fields := cast(dict[str, object], watch)).get("kind") == "page"
    ]


def _watched_now(database: sqlite3.Connection) -> set[str]:
    """The pages a routine of the user's watches now: the brief would only repeat what it brings."""
    return {
        url
        for (trigger,) in database.execute(
            "SELECT trigger_json FROM routines WHERE deleted = 0 AND trigger_json LIKE '%\"page\"%'"
        )
        for url in _page_urls(_watches(json.loads(trigger)))
    }


def _competitor_changes(
    database: sqlite3.Connection, since: float
) -> list[tuple[IndexedPage, str, float]]:
    """Each competitor's page a routine's run read differently from the run before since `since`
    and that no routine watches now: its company, its address and when, each page once at its
    latest change, latest first."""
    sites = _competitor_sites()
    if not sites:
        return []
    watched = _watched_now(database)
    read: dict[tuple[str, str], str] = {}
    changed: dict[str, tuple[IndexedPage, str, float]] = {}
    for routine_id, definition, observation, at in database.execute(_WATCH_RUNS, (since, since)):
        watches = _watches(cast(dict[str, object], json.loads(definition)).get("trigger"))
        for url in _page_urls(watches):
            company = _competitor_of(url, sites)
            text = _page_read(observation, url, len(watches))
            if company is None or text is None or url in watched:
                continue
            before = read.get((routine_id, url))
            read[routine_id, url] = text
            if before is not None and before != text and at >= since:
                changed[url] = (company, url, at)
    return sorted(changed.values(), key=lambda change: -change[2])


def _page_words(url: str) -> str:
    """`fieldline.com/pricing`: the page's address as the user reads it."""
    parsed = urlparse(url)
    return _bare(parsed.hostname or "") + parsed.path.rstrip("/")


def _ago(day: datetime.date, today: datetime.date) -> str:
    days = (today - day).days
    return "today" if days <= 0 else "yesterday" if days == 1 else f"{days} days ago"


def weekly_competitor_brief(database: sqlite3.Connection, now: float) -> Found | None:
    """The pages of competitors (companies the user labelled so in the Rolodex) that the user's
    routines watch and that read differently from the run before in the last `_CHANGED_DAYS`,
    latest first."""
    changes = _competitor_changes(database, now - _CHANGED_DAYS * _DAY)
    if not changes:
        return None
    today = user_day(now)
    subjects = subjects_of(company for company, _, _ in changes)
    if len(changes) == 1:
        company, url, at = changes[0]
        return Found(
            f"{company.name}'s page {_page_words(url)} changed {_ago(user_day(at), today)}.",
            subjects,
        )
    named = [
        f"{company.name}'s {_page_words(url)} ({_ago(user_day(at), today)})"
        for company, url, at in changes[:2]
    ]
    more = len(changes) - len(named)
    return Found(
        f"{len(changes)} competitor pages changed in the last week: "
        + listed([*named, *([counted(more, "more", "more")] if more else [])])
        + ".",
        subjects,
    )


def _late(deadline: float, today: datetime.date) -> str:
    days = (today - user_day(deadline)).days
    return "due today" if days <= 0 else "a day late" if days == 1 else f"{days} days late"


def overdue_tasks(database: sqlite3.Connection, now: float) -> Found | None:
    """The Open items past their deadline whose tracking the user hasn't stopped, once there are
    `_OVERDUE_AT_LEAST`, the most overdue first."""
    overdue = sorted(
        (
            item
            for item in open_items.open_now(database)
            if item.deadline is not None and item.deadline < now and item.monitoring != "stopped"
        ),
        key=lambda item: cast(float, item.deadline),
    )
    if len(overdue) < _OVERDUE_AT_LEAST:
        return None
    today = user_day(now)
    named = [
        f"{item.text.strip().rstrip('.')} ({_late(cast(float, item.deadline), today)})"
        for item in overdue[:2]
    ]
    more = len(overdue) - len(named)
    return Found(
        f"{len(overdue)} things Atlas is keeping track of are past their deadline: "
        + listed([*named, *([counted(more, "more", "more")] if more else [])])
        + "."
    )
