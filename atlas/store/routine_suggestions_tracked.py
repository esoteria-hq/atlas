"""Routine suggestions' evidence over what Atlas watches and keeps track of for the user, beyond
the Rolodex and the calendar: the competitors whose site no routine of theirs watches
(Marketing's Weekly competitor brief) and the Open items past their deadline (Operations'
Overdue tasks)."""

import datetime
import json
import sqlite3
from typing import cast
from urllib.parse import urlparse

from atlas.store import open_items
from atlas.store.rolodex_page_index import IndexedPage
from atlas.store.rolodex_people import Listing
from atlas.store.routine_suggestion_found import Found, counted, listed, subjects_of, user_day

# A competitor is a company whose Rolodex page carries one of these labels: the user's own word,
# as the Rolodex keeps labels.
_COMPETITOR_LABELS = frozenset({"competitor", "competitors"})
# Overdue Open items: fewer than this is a to-do, not work piling up.
_OVERDUE_AT_LEAST = 3


def _bare(host: str) -> str:
    return host.strip().casefold().removeprefix("www.")


def _strings(value: object) -> list[str]:
    return [str(each) for each in cast(list[object], value)] if isinstance(value, list) else []


def _competitor_sites(listing: Listing) -> dict[str, IndexedPage]:
    """The company page of each competitor, by each host of its site: the domains and website on
    its Rolodex page. A competitor with neither has no site to read."""
    sites: dict[str, IndexedPage] = {}
    for page in listing.companies:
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


def _watched_now(database: sqlite3.Connection) -> list[str]:
    """The address of each page a routine of the user's watches now."""
    return [
        str(fields.get("url"))
        for (trigger,) in database.execute(
            "SELECT trigger_json FROM routines WHERE deleted = 0 AND trigger_json LIKE '%\"page\"%'"
        )
        if isinstance(parsed := json.loads(trigger), dict)
        and isinstance(watches := cast(dict[str, object], parsed).get("watches"), list)
        for watch in cast(list[object], watches)
        if isinstance(watch, dict)
        and (fields := cast(dict[str, object], watch)).get("kind") == "page"
    ]


def weekly_competitor_brief(
    database: sqlite3.Connection, now: float, listing: Listing
) -> Found | None:
    """The competitors (companies the user labelled so in the Rolodex) with a site that no page a
    routine of the user's watches is on, by name: a weekly brief would read them."""
    sites = _competitor_sites(listing)
    watched = {
        company.path
        for url in _watched_now(database)
        if (company := _competitor_of(url, sites)) is not None
    }
    unwatched = list({p.path: p for p in sites.values() if p.path not in watched}.values())
    if not unwatched:
        return None
    subjects = subjects_of(unwatched)
    if len(unwatched) == 1:
        return Found(f"{unwatched[0].name} is a competitor and nothing watches its site.", subjects)
    more = len(unwatched) - 2
    named = [page.name for page in unwatched[:2]]
    return Found(
        listed([*named, *([counted(more, "more", "more")] if more else [])])
        + " are competitors and nothing watches their sites.",
        subjects,
    )


def _late(deadline: float, today: datetime.date) -> str:
    days = (today - user_day(deadline)).days
    return "due today" if days <= 0 else "a day late" if days == 1 else f"{days} days late"


def overdue_tasks(database: sqlite3.Connection, now: float, listing: Listing) -> Found | None:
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
