"""Routines Atlas suggests: a fixed catalogue, each of one work area and with an evidence check over
the user's own work (the Rolodex's pages and deals, the calendar Atlas read, their connections and
routines, the pages their routines watch, the Open items) that returns what it found (one
sentence, the Rolodex pages it names and what is at stake, the worth of the deals behind it), or
nothing. A suggestion shows only while its evidence holds, no equivalent routine exists and the
user hasn't dismissed it in the last 30 days. No network and no model."""

import datetime
import json
import re
import sqlite3
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any, cast
from urllib.parse import urlparse

from atlas.apps_crm import CRM_APPS
from atlas.config import FINANCE_SWITCHES, finance_switched_on, rep_timezone
from atlas.store import open_items, rolodex_pages, routines, worth
from atlas.store.connections import PROVIDER_NAMES, list_connections
from atlas.store.db import transaction
from atlas.store.rolodex_page_index import IndexedPage
from atlas.store.rolodex_people import (
    Deal,
    deals,
    last_in_touch,
    outside,
    page_for_address,
    people_on,
    rep_addresses,
)
from atlas.store.worth import Worth
from atlas.work_areas import WorkArea

_DAY = 86_400.0
# A dismissed suggestion stays away this long (the page's toast says so).
DISMISSED_DAYS = 30
# Someone waiting on the user's reply counts from a day after they wrote, until two weeks have
# passed (then they have gone quiet instead).
_WAITING_FROM_DAYS = 1
_WAITING_UNTIL_DAYS = 14
# A deal has gone quiet when no one on it has been in touch for this many days.
_QUIET_DAYS = 12
# Replies and promises owed: fewer than this is a to-do, not a routine.
_OWED_AT_LEAST = 2
# Meetings this far ahead count towards briefing before them.
_MEETINGS_AHEAD_DAYS = 7
# The people the user works with: never a vendor, a pitch, a colleague or someone personal.
_AT_WORK = frozenset({"client", "prospect", "partner", "investor", "advisor"})
_CRMS = frozenset({"hubspot", "salesforce", "pipedrive", *(app.id for app in CRM_APPS)})
# The apps that hold the user's mail: the routine reader's "email" (`ANY_APP_OF`).
_MAIL = frozenset({"google", "microsoft"})
# A Save deal (a renewal, an expansion) closes soon when its close date is this many days ahead or
# fewer: long enough to still act on what it needs.
CLOSING_DAYS = 60
# The apps that hold the user's money, each read live: every finance provider but Link, which
# pays and holds no books.
_MONEY_APPS = frozenset(FINANCE_SWITCHES) - {"link"}
# The most Rolodex pages a suggestion names: the tile draws two faces, the card three names.
_MOST_SUBJECTS = 3
# A competitor is a company whose Rolodex page carries one of these labels: the user's own word,
# as the Rolodex keeps labels.
_COMPETITOR_LABELS = frozenset({"competitor", "competitors"})
# A competitor's page changed lately when a routine's run read it differently from the run before
# within this many days.
_CHANGED_DAYS = 7
# Overdue Open items: fewer than this is a to-do, not work piling up.
_OVERDUE_AT_LEAST = 3


@dataclass(frozen=True)
class Subject:
    """A Rolodex page a suggestion's evidence names: a person or a company."""

    name: str
    # Its path in the Rolodex: `people/<slug>.md` or `companies/<slug>.md`.
    page: str


@dataclass(frozen=True)
class Found:
    """What a check found in the user's work: its sentence, the pages it names (most relevant
    first, `_MOST_SUBJECTS` at most) and what is at stake, the largest open deal behind it with
    an amount; none when no deal is behind it or none has one."""

    evidence: str
    subjects: tuple[Subject, ...] = ()
    figure: Worth | None = None


type Check = Callable[[sqlite3.Connection, float], Found | None]


@dataclass(frozen=True)
class Template:
    id: str
    # The area of the user's business its routine works in: its runs are placed there.
    area: WorkArea
    name: str
    # What it does, as the card says it under its name.
    what: str
    # When it runs, in the user's words.
    cadence: str
    # The routine Add saves: its cron schedule (in the user's time zone) and its instruction. None
    # for a suggestion whose Add switches on `turns_on`, one of Atlas's built-in routines.
    schedule: str | None
    instruction: str
    turns_on: str | None
    check: Check


@dataclass(frozen=True)
class Suggestion:
    template: Template
    # What Atlas saw in the user's work that earned it.
    evidence: str
    subjects: tuple[Subject, ...]
    figure: Worth | None


def _subjects(pages: Iterable[IndexedPage]) -> tuple[Subject, ...]:
    """The first `_MOST_SUBJECTS` of `pages`, each once, in order."""
    found: list[Subject] = []
    for page in pages:
        if len(found) == _MOST_SUBJECTS:
            break
        if all(each.page != page.path for each in found):
            found.append(Subject(page.name, page.path))
    return tuple(found)


def _largest(worths: Iterable[Worth | None]) -> Worth | None:
    """The largest of `worths`, compared within one currency only: the user's main one (USD) when
    any is in it, else the first's."""
    priced = [each for each in worths if each is not None]
    if not priced:
        return None
    currency = "USD" if any(each.currency == "USD" for each in priced) else priced[0].currency
    return max((each for each in priced if each.currency == currency), key=lambda w: w.amount_cents)


def _people_worth(pages: Iterable[IndexedPage]) -> Worth | None:
    return worth.worth_of_people([page.path for page in pages])


def _listed(words: list[str]) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def _counted(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _days_since(page: IndexedPage, now: float) -> int | None:
    """Whole days from the person's last touch, by the date on their page, to the user's day."""
    touched = page.top.get("last_touch")
    try:
        day = datetime.date.fromisoformat(str(touched)[:10]) if touched else None
    except ValueError:
        return None
    return (_today(now) - day).days if day else None


def _working_with(page: IndexedPage) -> bool:
    top = page.top
    return (
        top.get("relationship") in _AT_WORK
        and top.get("colleague") is not True
        and top.get("pitch") is not True
        and not top.get("left_out")
    )


def _deals_gone_cold(database: sqlite3.Connection, now: float) -> Found | None:
    """Open deals no one on them has been in touch about for `_QUIET_DAYS`, longest quiet first,
    each named with whoever on it was in touch last; the largest of them is what is at stake."""
    people = rolodex_pages.listed("person")
    quiet: list[tuple[Deal, IndexedPage, int]] = []
    for deal in deals():
        touched = last_in_touch(deal, people) if deal.open else None
        if touched is None:
            continue
        last, day = touched
        days = (_today(now) - day).days
        if days >= _QUIET_DAYS:
            quiet.append((deal, last, days))
    if not quiet:
        return None
    ranked = sorted(quiet, key=lambda q: -q[2])
    subjects = _subjects(who for _, who, _ in ranked)
    figure = _largest(worth.worth_of_deal(deal.key) for deal, _, _ in ranked)
    if len(ranked) == 1:
        deal, who, days = ranked[0]
        return Found(
            f"{deal.name} has gone quiet: you and {who.name} were last in touch {days} days ago.",
            subjects,
            figure,
        )
    named = [f"{deal.name} ({who.name}, {days} days)" for deal, who, days in ranked[:2]]
    more = len(ranked) - len(named)
    return Found(
        f"{len(ranked)} open deals have gone quiet: "
        + _listed([*named, *([_counted(more, "more", "more")] if more else [])])
        + ".",
        subjects,
        figure,
    )


def _replies_i_owe(database: sqlite3.Connection, now: float) -> Found | None:
    """People the user works with who are waiting on their reply, a day to two weeks after they
    were last in touch, and the user's own promises still open on the pages; what is at stake is
    the largest open deal any of them is on."""
    people = [p for p in rolodex_pages.listed("person") if not p.top.get("left_out")]
    waiting = sorted(
        (
            (days, p)
            for p in people
            if _working_with(p)
            and p.top.get("waiting_on_user") is True
            and (days := _days_since(p, now)) is not None
            and _WAITING_FROM_DAYS <= days <= _WAITING_UNTIL_DAYS
        ),
        key=lambda pair: -pair[0],
    )
    promisers = [
        (p, owed_here)
        for p in people
        if (
            owed_here := sum(
                1
                for owed in cast("list[Any]", p.top.get("owes") or [])
                if isinstance(owed, dict) and cast("dict[str, Any]", owed).get("who") == "user"
            )
        )
    ]
    promised = sum(owed_here for _, owed_here in promisers)
    if len(waiting) + promised < _OWED_AT_LEAST:
        return None
    parts: list[str] = []
    if waiting:
        names = [p.name for _, p in waiting[:3]]
        if len(waiting) > 3:
            names.append(_counted(len(waiting) - 3, "other", "others"))
        verb = "is" if len(waiting) == 1 else "are"
        parts.append(f"{_listed(names)} {verb} waiting on your reply")
    if promised:
        verb = "is" if promised == 1 else "are"
        parts.append(f"{_counted(promised, 'thing', 'things')} you promised {verb} still open")
    sentence = ", and ".join(parts)
    owed_to = [*(p for _, p in waiting), *(p for p, _ in promisers)]
    return Found(
        sentence[0].upper() + sentence[1:] + ".", _subjects(owed_to), _people_worth(owed_to)
    )


def _brief_before_meetings(database: sqlite3.Connection, now: float) -> Found | None:
    """Pre-meeting briefs switched off while meetings with people outside the user's company are
    on the calendar Atlas read this week; the first one's guest is named, with their deal."""
    brief = routines.find(database, "brief:pre")
    if brief is None or (brief.enabled and not brief.deleted):
        return None
    own = rep_addresses(database)
    coming: list[tuple[float, str, str]] = []
    for start, title, attendees in _meetings_ahead(database, now):
        guests = [a for a in attendees if outside(a, own)]
        if guests:
            coming.append((start, title, guests[0]))
    if not coming:
        return None
    _, title, guest = min(coming)
    page = page_for_address(guest)
    about = f" ({title})" if title else ""
    guests = [page] if page else []
    return Found(
        "Pre-meeting briefs are off, and you have "
        + _counted(len(coming), "meeting", "meetings")
        + " with people outside your company this week, the first with"
        + f" {page.name if page else guest}{about}.",
        _subjects(guests),
        _people_worth(guests),
    )


def _meetings_ahead(database: sqlite3.Connection, now: float) -> list[tuple[float, str, list[str]]]:
    """The meetings on the calendar Atlas read in the coming week, not declined and not all day:
    each one's start, title and attendees."""
    found: list[tuple[float, str, list[str]]] = []
    for (snapshot,) in database.execute(
        "SELECT snapshot FROM meetings WHERE connection_id IS NOT NULL"
    ):
        meeting = cast("dict[str, Any]", json.loads(snapshot))
        start = _start(meeting)
        if (
            start is None
            or not now < start <= now + _MEETINGS_AHEAD_DAYS * _DAY
            or meeting.get("declined")
            or meeting.get("all_day")
        ):
            continue
        attendees = cast("list[object]", meeting.get("attendees") or [])
        found.append((start, str(meeting.get("title") or ""), [str(a) for a in attendees]))
    return found


def _start(meeting: dict[str, Any]) -> float | None:
    try:
        return datetime.datetime.fromisoformat(str(meeting.get("start"))).timestamp()
    except ValueError:
        return None


def _connected(database: sqlite3.Connection, providers: frozenset[str]) -> str | None:
    """The name of the first-connected of `providers` still connected, or None."""
    found = next(
        (
            c
            for c in sorted(list_connections(database), key=lambda c: c.connected_at)
            if c.provider in providers and c.state == "connected"
        ),
        None,
    )
    return PROVIDER_NAMES.get(found.provider, found.provider) if found else None


def _weekly_pipeline_read(database: sqlite3.Connection, now: float) -> Found | None:
    """A connected CRM, and open deals for a read to go over."""
    crm = _connected(database, _CRMS)
    if crm is None:
        return None
    open_deals = sum(1 for deal in deals() if deal.open)
    if not open_deals:
        return None
    held = _counted(open_deals, "open deal", "open deals")
    return Found(f"{crm} is connected and your Rolodex holds {held}.")


def _named_some(companies: list[IndexedPage]) -> str:
    """The first two names, then how many more."""
    more = len(companies) - 2
    names = [c.name for c in companies[:2]]
    return _listed([*names, *([_counted(more, "more", "more")] if more > 0 else [])])


def _companies_with(relationships: frozenset[str]) -> list[IndexedPage]:
    """The Rolodex's companies with an open deal or one of `relationships`."""
    with_deals = {deal.company for deal in deals() if deal.open}
    return [
        c
        for c in rolodex_pages.listed("company")
        if c.path in with_deals or c.top.get("relationship") in relationships
    ]


def _overnight_prospecting(database: sqlite3.Connection, now: float) -> Found | None:
    """Customers to find more people like (the companies with an open deal or that are clients),
    and a mailbox for the drafts."""
    mail = _connected(database, _MAIL)
    customers = _companies_with(frozenset({"client"}))
    if mail is None or not customers:
        return None
    return Found(
        f"You have open deals or clients at {_named_some(customers)}, and {mail} is connected"
        " for the drafts.",
        _subjects(customers[:2]),
    )


def _account_news(database: sqlite3.Connection, now: float) -> Found | None:
    """The user's key accounts: the companies with an open deal or that are their clients."""
    accounts = _companies_with(frozenset({"client"}))
    if not accounts:
        return None
    return Found(
        f"You have open deals or clients at {_named_some(accounts)}.", _subjects(accounts[:2])
    )


def _manager_one_on_one_prep(database: sqlite3.Connection, now: float) -> Found | None:
    """A meeting this week, on the calendar Atlas read, with one person from the user's own
    company: perhaps their manager, which a run judges from the user's work. No money: it is a
    colleague's."""
    own = rep_addresses(database)
    coming: list[tuple[float, str, str]] = []
    for start, title, attendees in _meetings_ahead(database, now):
        others = [a for a in attendees if a.strip().lower() not in own]
        if len(others) == 1 and not outside(others[0], own):
            coming.append((start, title, others[0]))
    if not coming:
        return None
    _, title, colleague = min(coming)
    page = page_for_address(colleague)
    about = f" ({title})" if title else ""
    return Found(
        f"You have a one-on-one with {page.name if page else colleague} from your company"
        f" this week{about}.",
        _subjects([page] if page else []),
    )


def _companies_to_contact(database: sqlite3.Connection, now: float) -> Found | None:
    """Companies in the Rolodex for a list to rank: those the user sells to (an open deal, or
    clients) and their prospects, never partners, investors or advisors."""
    companies = _companies_with(frozenset({"client", "prospect"}))
    if not companies:
        return None
    return Found(
        f"You have open deals, clients or prospects at {_named_some(companies)}.",
        _subjects(companies[:2]),
    )


def _today(now: float) -> datetime.date:
    """The user's day at `now`, in their time zone: a deal's close date is a day of theirs."""
    return datetime.datetime.fromtimestamp(now, rep_timezone() or datetime.UTC).date()


def _closes_in(deal: Deal, today: datetime.date) -> int | None:
    """Whole days from `today` to the deal's close date; None when it has none."""
    try:
        return (datetime.date.fromisoformat(deal.close[:10]) - today).days if deal.close else None
    except ValueError:
        return None


def _day_words(day: datetime.date) -> str:
    return f"{day.day} {day:%B}"


def _renewals_closing_soon(database: sqlite3.Connection, now: float) -> Found | None:
    """Open Save deals (a renewal, an expansion, a deal with a customer won before) whose close
    date is today or up to `CLOSING_DAYS` ahead, soonest first, with their people and the largest
    one's worth."""
    today = _today(now)
    every = deals()
    people = rolodex_pages.listed("person")
    closing = sorted(
        (
            (days, deal)
            for deal in every
            if deal.open
            and worth.book_of_deal(deal, every) == "save"
            and (days := _closes_in(deal, today)) is not None
            and 0 <= days <= CLOSING_DAYS
        ),
        key=lambda pair: pair[0],
    )
    if not closing:
        return None
    subjects = _subjects(p for _, deal in closing for p in people_on(deal, people))
    figure = _largest(worth.worth_of_deal(deal.key) for _, deal in closing)
    if len(closing) == 1:
        days, deal = closing[0]
        close = today + datetime.timedelta(days=days)
        when = (
            "today" if days == 0 else f"on {_day_words(close)}, in {_counted(days, 'day', 'days')}"
        )
        return Found(f"{deal.name} closes {when}.", subjects, figure)
    named = [f"{deal.name} in {_counted(days, 'day', 'days')}" for days, deal in closing[:2]]
    more = len(closing) - len(named)
    return Found(
        f"{len(closing)} renewals close in the next {CLOSING_DAYS} days: "
        + _listed([*named, *([_counted(more, "more", "more")] if more else [])])
        + ".",
        subjects,
        figure,
    )


def _routines_text(database: sqlite3.Connection) -> list[str]:
    """The name and instruction of each routine of the user's own (not one of Atlas's built-ins,
    not deleted)."""
    rows = database.execute(
        "SELECT name, instruction FROM routines WHERE deleted = 0 AND id NOT LIKE 'brief:%'"
    ).fetchall()
    return [f"{name}\n{instruction}" for name, instruction in rows]


def _weekly_money_read(database: sqlite3.Connection, now: float) -> Found | None:
    """The money apps connected (and switched on), first connected first, that no routine of the
    user's names as a whole word, spelled as the app spells it: "ramp up" reads no Ramp."""
    texts = _routines_text(database)
    unread = [
        name
        for name in _all_connected(database, _MONEY_APPS)
        if not any(_names(text, name) for text in texts)
    ]
    if not unread:
        return None
    if len(unread) == 1:
        return Found(f"{unread[0]} is connected, and none of your routines reads it.")
    return Found(f"{_listed(unread)} are connected, and none of your routines reads them.")


def _all_connected(database: sqlite3.Connection, providers: frozenset[str]) -> list[str]:
    """The names of `providers` still connected and switched on, first connected first, each
    once."""
    found = [
        PROVIDER_NAMES.get(c.provider, c.provider)
        for c in sorted(list_connections(database), key=lambda c: c.connected_at)
        if c.provider in providers and c.state == "connected" and finance_switched_on(c.provider)
    ]
    return list(dict.fromkeys(found))


def _names(text: str, app: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(app)}(?![\w-])", text) is not None


def _day_of(at: float) -> datetime.date:
    return datetime.datetime.fromtimestamp(at, rep_timezone() or datetime.UTC).date()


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


def _competitor_changes(
    database: sqlite3.Connection, since: float
) -> list[tuple[IndexedPage, str, float]]:
    """Each competitor's page the user's routines watch that a run read differently from the run
    before since `since`: its company, its address and when, each page once at its latest
    change, latest first."""
    sites = _competitor_sites()
    if not sites:
        return []
    read: dict[tuple[str, str], str] = {}
    changed: dict[str, tuple[IndexedPage, str, float]] = {}
    for routine_id, definition, observation, at in database.execute(_WATCH_RUNS, (since, since)):
        trigger = cast(dict[str, Any], json.loads(definition)).get("trigger")
        watches: object = (
            cast(dict[str, object], trigger).get("watches") if isinstance(trigger, dict) else None
        )
        watched = cast(list[object], watches) if isinstance(watches, list) else []
        for watch in watched:
            fields = cast(dict[str, object], watch) if isinstance(watch, dict) else {}
            if fields.get("kind") != "page":
                continue
            url = str(fields.get("url"))
            company = _competitor_of(url, sites)
            text = _page_read(observation, url, len(watched))
            if company is None or text is None:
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


def _weekly_competitor_brief(database: sqlite3.Connection, now: float) -> Found | None:
    """The pages of competitors (companies the user labelled so in the Rolodex) that the user's
    routines watch and that read differently from the run before in the last `_CHANGED_DAYS`,
    latest first."""
    changes = _competitor_changes(database, now - _CHANGED_DAYS * _DAY)
    if not changes:
        return None
    today = _today(now)
    subjects = _subjects(company for company, _, _ in changes)
    if len(changes) == 1:
        company, url, at = changes[0]
        return Found(
            f"{company.name}'s page {_page_words(url)} changed {_ago(_day_of(at), today)}.",
            subjects,
        )
    named = [
        f"{company.name}'s {_page_words(url)} ({_ago(_day_of(at), today)})"
        for company, url, at in changes[:2]
    ]
    more = len(changes) - len(named)
    return Found(
        f"{len(changes)} competitor pages changed in the last week: "
        + _listed([*named, *([_counted(more, "more", "more")] if more else [])])
        + ".",
        subjects,
    )


def _late(deadline: float, today: datetime.date) -> str:
    days = (today - _day_of(deadline)).days
    return "due today" if days <= 0 else "a day late" if days == 1 else f"{days} days late"


def _overdue_tasks(database: sqlite3.Connection, now: float) -> Found | None:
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
    today = _today(now)
    named = [
        f"{item.text.strip().rstrip('.')} ({_late(cast(float, item.deadline), today)})"
        for item in overdue[:2]
    ]
    more = len(overdue) - len(named)
    return Found(
        f"{len(overdue)} things Atlas is keeping track of are past their deadline: "
        + _listed([*named, *([_counted(more, "more", "more")] if more else [])])
        + "."
    )


CATALOGUE: tuple[Template, ...] = (
    Template(
        id="deals-gone-cold",
        area="sales",
        name="Deals gone cold",
        what="finds the open deals whose people went quiet and drafts a check-in for each",
        cadence="every Monday at 9 am",
        schedule="0 9 * * 1",
        instruction=(
            "Look through my open deals in the Rolodex for people who have gone quiet: twelve"
            " days or more since we last wrote, after we had both written. Order them by the deal's"
            " amount in the Rolodex and show each amount as potential Grow. For each, read the"
            " latest thread and check what's already planned (a meeting, a follow-up already"
            " waiting, a date they said they'd come back by). Where a check-in would help, draft"
            " a short, specific email from me that picks up where we left off, starting with the"
            " biggest; where it wouldn't, say why in one line. Send nothing to anyone yourself.\n"
            "The list comes to me as this routine's result, and each draft waits on Approvals"
            " for my review. When no open deal has gone quiet, finish quietly without telling me."
        ),
        turns_on=None,
        check=_deals_gone_cold,
    ),
    Template(
        id="replies-i-owe",
        area="sales",
        name="Replies I owe",
        what="lists who is waiting on your reply and what you promised, with a draft for each",
        cadence="every weekday at 8 am",
        schedule="0 8 * * 1-5",
        instruction=(
            "Find the people I work with who wrote to me last, by email or in a Slack thread,"
            " and are still waiting on my reply, and the promises I made that are still open."
            " Skip any I've already handled elsewhere or that already have a draft waiting. For"
            " each, say who it's from, what they asked for and how long they've waited, most"
            " urgent first, and draft the reply or follow-through from me where they wrote. List"
            " them in one short note, and send nothing to anyone yourself.\n"
            "The note comes to me as this routine's result, and each draft waits on Approvals"
            " for my review. When no one is waiting on me and nothing I promised is open, finish"
            " quietly without telling me."
        ),
        turns_on=None,
        check=_replies_i_owe,
    ),
    Template(
        id="brief-before-meetings",
        area="operations",
        name="Brief before every external meeting",
        what="turns pre-meeting briefs back on: who you're meeting, the deal and what to ask",
        cadence="the day before a first outside meeting, an hour before the rest",
        schedule=None,
        instruction="",
        turns_on="brief:pre",
        check=_brief_before_meetings,
    ),
    Template(
        id="weekly-pipeline-read",
        area="sales",
        name="Weekly pipeline read",
        what="reads your open deals: what moved, what stalled and what each needs next week",
        cadence="every Friday at 4 pm",
        schedule="0 16 * * 5",
        instruction=(
            "Read my open deals in my connected CRM and in the Rolodex. Write a short pipeline"
            " read: what moved this week, what stalled, the deals closing soonest, and the one"
            " thing each needs from me next week. Read only; draft nothing.\n"
            "The read comes to me as this routine's result. When no open deal moved, stalled or"
            " comes due, send me one line saying so."
        ),
        turns_on=None,
        check=_weekly_pipeline_read,
    ),
    Template(
        id="overnight-prospecting",
        area="sales",
        name="Overnight prospecting",
        what="finds new people to reach out to while you sleep, with a draft email for each",
        cadence="every weekday at 3 am",
        schedule="0 3 * * 1-5",
        instruction=(
            "While I sleep, find new people worth reaching out to who look like the customers I"
            " already sell to: my clients and open deals in the Rolodex, and in my CRM if one is"
            " connected."
            " Skip anyone already in the Rolodex or my CRM, anyone I've left out and anyone I've"
            " written to before. Research each one: their role, their company and one recent,"
            " specific reason to write now, with its source. Draft a short first email from me to"
            " each, built on that reason, so the drafts are ready by morning. Send nothing to"
            " anyone yourself.\n"
            "The list comes to me as this routine's result, and each draft waits for my review."
            " When you find no one new worth writing to, finish quietly without telling me."
        ),
        turns_on=None,
        check=_overnight_prospecting,
    ),
    Template(
        id="account-news",
        area="sales",
        name="Account news",
        what="checks your key accounts for new posts by their leaders, talks and company news",
        cadence="every Monday at 7 am",
        schedule="0 7 * * 1",
        instruction=(
            "Check my key accounts, the companies where I have an open deal or that are my"
            " clients, for anything new since the last run: posts by their leaders, talks they"
            " gave, and company news such as funding, launches, leadership changes or hiring for"
            " a new initiative. Keep only items published since the last run, each with its"
            " date, its source link and one line on what it means for our work with them, grouped"
            " by account, newest first. Read only; draft nothing.\n"
            "The news comes to me as this routine's result. When nothing is new at any of my"
            " accounts, finish quietly without telling me."
        ),
        turns_on=None,
        check=_account_news,
    ),
    Template(
        id="manager-one-on-one-prep",
        area="operations",
        name="Manager 1:1 prep",
        what="preps your 1:1 with your manager: what changed in your deals and what you promised",
        cadence="at 7 am on the day of your 1:1",
        schedule="0 7 * * 1-5",
        instruction=(
            "Check whether I have my regular one-on-one with my manager today. If I do, prepare"
            " me for it: what changed in my deals since our last one-on-one (moved, stalled, won,"
            " lost or new), and what I promised my manager last time, with where each promise"
            " stands now. Read only; draft nothing.\n"
            "The prep comes to me as this routine's result. When I have no one-on-one with my"
            " manager today, finish quietly without telling me."
        ),
        turns_on=None,
        check=_manager_one_on_one_prep,
    ),
    Template(
        id="companies-to-contact",
        area="sales",
        name="Companies to contact this week",
        what="ranks the companies most worth contacting this week, with why for each",
        cadence="every Monday at 8 am",
        schedule="0 8 * * 1",
        instruction=(
            "Rank the companies most worth contacting this week, from the Rolodex and my CRM if"
            " one is connected: accounts with fresh news or buying signals, deals that need a"
            " push, and good-fit companies we haven't talked to lately. For each, give one line on"
            " why now, with its source, and who to contact there. Read only; draft nothing.\n"
            "The ranked list comes to me as this routine's result. When no company stands out"
            " this week, send me one line saying so."
        ),
        turns_on=None,
        check=_companies_to_contact,
    ),
    Template(
        id="renewals-closing-soon",
        area="finance",
        name="Renewals closing soon",
        what="watches the renewals closing in the next two months and what each still needs",
        cadence="every Monday at 10 am",
        schedule="0 10 * * 1",
        instruction=(
            "Look through my open renewals and other deals that keep an existing customer, in the"
            " Rolodex and in my CRM if one is connected, for those closing in the next 60 days."
            " For each, read the latest thread and check where it stands: whether the customer"
            " has confirmed, what is still open (pricing, paperwork, a signer, a meeting) and the"
            " date it closes. Order them by the deal's amount in the Rolodex and show each amount"
            " as potential Save. Where one needs a push, draft a short, specific email from me"
            " that moves it on; where it doesn't, say why in one line. Send nothing to anyone"
            " yourself.\n"
            "The list comes to me as this routine's result, and each draft waits on Approvals"
            " for my review. When no renewal closes in the next 60 days, finish quietly without"
            " telling me."
        ),
        turns_on=None,
        check=_renewals_closing_soon,
    ),
    Template(
        id="weekly-money-read",
        area="finance",
        name="Weekly money read",
        what="reads your money app each week: money in and out, new spend and bills coming due",
        cadence="every Friday at 3 pm",
        schedule="0 15 * * 5",
        instruction=(
            "Read my connected money apps for the week that ended: money in and money out, the"
            " balance where the app shows one, spend that is new or went up (a new vendor, a"
            " subscription that renewed or rose), and bills or invoices coming due in the next"
            " two weeks, each with its amount and date. Write a short money read: what changed"
            " and the one or two things worth my attention. Read only; change nothing and pay"
            " nothing.\n"
            "The read comes to me as this routine's result. When nothing changed and nothing"
            " comes due, send me one line saying so."
        ),
        turns_on=None,
        check=_weekly_money_read,
    ),
    Template(
        id="weekly-competitor-brief",
        area="marketing",
        name="Weekly competitor brief",
        what="reads your competitors' sites each week: what changed in their pricing, offers and"
        " launches, and what it means for you",
        cadence="every Monday at 8 am",
        schedule="0 8 * * 1",
        instruction=(
            "Read the sites of the companies I've called competitors in the Rolodex: their home,"
            " pricing and main product pages, and anything they launched or announced since the"
            " last run. Say what changed (prices, plans, offers, launches, messaging), each with"
            " its link and the date you saw it, one competitor at a time, and one or two lines on"
            " what it means for us. Read only; draft nothing.\n"
            "The brief comes to me as this routine's result. When nothing changed at any"
            " competitor, finish quietly without telling me."
        ),
        turns_on=None,
        check=_weekly_competitor_brief,
    ),
    Template(
        id="overdue-tasks",
        area="operations",
        name="Overdue tasks",
        what="goes through what's past its deadline each weekday: chases what others owe you and"
        " drafts what you owe",
        cadence="every weekday at 9 am",
        schedule="0 9 * * 1-5",
        instruction=(
            "Go through what is past its deadline: the things you're keeping track of for me, and"
            " the overdue tasks assigned to me in my connected project apps. For each, say what it"
            " is, whose move it is and how late it is, most overdue first. Where someone owes me,"
            " draft a short, friendly nudge from me; where I owe it, draft it where you can, or"
            " name the one next step. Send nothing to anyone yourself.\n"
            "The list comes to me as this routine's result, and each draft waits on Approvals"
            " for my review. When nothing is overdue, finish quietly without telling me."
        ),
        turns_on=None,
        check=_overdue_tasks,
    ),
)


def template(suggestion_id: str) -> Template | None:
    return next((t for t in CATALOGUE if t.id == suggestion_id), None)


def held(database: sqlite3.Connection, suggestion: Template) -> bool:
    """An equivalent routine exists: the built-in it turns on is on, the routine its Add saved is
    still there, or one of the user's own goes by its name."""
    if suggestion.turns_on:
        brief = routines.find(database, suggestion.turns_on)
        return brief is None or (brief.enabled and not brief.deleted)
    return (
        database.execute(
            "SELECT 1 FROM routines WHERE deleted = 0 AND (lower(name) = lower(?) OR id ="
            " (SELECT routine_id FROM routine_suggestions WHERE id = ?))",
            (suggestion.name, suggestion.id),
        ).fetchone()
        is not None
    )


def suggestions(
    database: sqlite3.Connection, *, now: float, area: WorkArea | None = None
) -> list[Suggestion]:
    """The catalogue's suggestions whose evidence holds now, in catalogue order: `area`'s only,
    when given."""
    dismissed = {
        row[0]
        for row in database.execute(
            "SELECT id FROM routine_suggestions WHERE dismissed_at > ?",
            (now - DISMISSED_DAYS * _DAY,),
        )
    }
    found: list[Suggestion] = []
    for each in CATALOGUE:
        if area is not None and each.area != area:
            continue
        if each.id in dismissed or held(database, each):
            continue
        if what := each.check(database, now):
            found.append(Suggestion(each, what.evidence, what.subjects, what.figure))
    return found


def dismiss(database: sqlite3.Connection, suggestion_id: str, *, now: float) -> None:
    with transaction(database):
        database.execute(
            "INSERT INTO routine_suggestions (id, dismissed_at) VALUES (?, ?)"
            " ON CONFLICT (id) DO UPDATE SET dismissed_at = excluded.dismissed_at",
            (suggestion_id, now),
        )


def restore(database: sqlite3.Connection, suggestion_id: str) -> None:
    with transaction(database):
        database.execute(
            "UPDATE routine_suggestions SET dismissed_at = NULL WHERE id = ?", (suggestion_id,)
        )


def area_of_added(database: sqlite3.Connection, routine_id: str) -> WorkArea | None:
    """The area of the suggestion whose Add saved the routine `routine_id`; None for a routine
    no suggestion saved."""
    row = database.execute(
        "SELECT id FROM routine_suggestions WHERE routine_id = ?", (routine_id,)
    ).fetchone()
    suggestion = template(row[0]) if row else None
    return suggestion.area if suggestion else None


def added(database: sqlite3.Connection, suggestion_id: str, routine_id: str) -> None:
    """Records the routine a suggestion's Add saved, which stands for it from then on."""
    with transaction(database):
        database.execute(
            "INSERT INTO routine_suggestions (id, routine_id) VALUES (?, ?)"
            " ON CONFLICT (id) DO UPDATE SET routine_id = excluded.routine_id,"
            " dismissed_at = NULL",
            (suggestion_id, routine_id),
        )
