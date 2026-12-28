"""The Rolodex's pages for the app (rolodex.pages, rolodex.page, rolodex.source, rolodex.history,
rolodex.undo) and the files the user hands in for it, kept for a reading (rolodex.upload_csv,
rolodex.upload_linkedin, rolodex.linkedin_file)."""

from __future__ import annotations

import asyncio
import functools
import re
import sqlite3
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import TYPE_CHECKING, Any, cast, get_args

from atlas import config, paths
from atlas.api import rolodex_manage, rolodex_overviews
from atlas.api.contracts.rolodex_csv import RolodexUploadCsvParams, RolodexUploadCsvResult
from atlas.api.contracts.rolodex_linkedin import (
    RolodexLinkedinFileParams,
    RolodexLinkedinFileResult,
    RolodexUploadLinkedinParams,
    RolodexUploadLinkedinResult,
)
from atlas.api.contracts.rolodex_pages import (
    LeftOutBy,
    ListTab,
    OpenDeal,
    PageConnection,
    PageDeal,
    PageKind,
    PageLink,
    PageOverview,
    PageOwed,
    PagePerson,
    PageSection,
    PageStanding,
    ReachEntry,
    RolodexChange,
    RolodexCreateParams,
    RolodexCreateResult,
    RolodexFillStopped,
    RolodexFirstFill,
    RolodexHistoryParams,
    RolodexHistoryResult,
    RolodexMergeParams,
    RolodexMergeResult,
    RolodexPage,
    RolodexPageEntry,
    RolodexPageParams,
    RolodexPageResult,
    RolodexPagesParams,
    RolodexPagesResult,
    RolodexSourceParams,
    RolodexSourceResult,
    RolodexTab,
    RolodexUndoParams,
    RolodexUndoResult,
    TabCount,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import after_the_answer, rpc
from atlas.api.rolodex_reading import first_fill
from atlas.api.rolodex_undone import close_undone, figures_off
from atlas.api.rpc_errors import RpcError
from atlas.approvals import card_worth
from atlas.memory.addressing import as_you
from atlas.store import rolodex_connections, rolodex_history, rolodex_people, rolodex_uploads
from atlas.store import rolodex_pages as pages
from atlas.store.connections import list_connections
from atlas.store.rolodex_deal_pages import entry_named
from atlas.store.rolodex_overview import Overview
from atlas.store.rolodex_page_index import IndexedPage
from atlas.store.rolodex_pages import Commit, Refused
from atlas.store.rolodex_people import Deal, Listing
from atlas.store.rolodex_sections import sections
from atlas.store.rolodex_top_block import (
    SHOWN_KINDS,
    Kind,
    company_name,
    is_page_path,
    kind_of_path,
    split_page,
)
from atlas.store.rolodex_uploads import UploadKind

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection
    from atlas.devices.devices import Devices

_WORK_TABS: dict[str, RolodexTab] = {
    "client": "clients",
    "prospect": "prospects",
    "partner": "partners",
    "investor": "investors",
    "advisor": "advisors",
    "vendor": "vendors",
    "personal": "personal",
}
_STALE_AFTER = 90 * 86400
_UNDO_WORDS = "Undo, from History"
_UNDO_REFUSED = (
    "People as it is now can't take that change back. Ask Atlas in chat to change the page instead."
)
# Every list, in the order a page's `shown_on` and the counts name them.
LIST_TABS: tuple[ListTab, ...] = get_args(ListTab.__value__)
_GOES_COLD = frozenset({"clients", "prospects", "partners", "investors", "advisors"})
_QUIET_DAYS = 12
_LAPSED_DAYS = 21
_OWN_LIST: dict[str, ListTab] = {"company": "companies", "deal": "deals", "topic": "topics"}
_PIPELINE = frozenset({"clients", "prospects"})


def tab_of(top: Mapping[str, Any]) -> RolodexTab | None:
    """The tab a person's top block puts them on; None for someone the user doesn't need."""
    if top.get("colleague"):
        return "colleagues"
    if top.get("pitch"):
        return "pitches"
    relationship = top.get("relationship")
    if relationship == "not_needed":
        return None
    if isinstance(relationship, str) and relationship in _WORK_TABS:
        return _WORK_TABS[relationship]
    return "no_reply_yet" if top.get("waiting_on_user") else "not_sure_yet"


def page_entry(
    page: IndexedPage,
    names: Mapping[str, str],
    open_deal: OpenDeal | None,
    shown_on: list[ListTab],
    deal: PageDeal | None = None,
) -> RolodexPageEntry:
    top = page.top
    company = top.get("company") if isinstance(top.get("company"), str) else None
    left_out = top.get("left_out")
    owes = _items(top, "owes")
    return RolodexPageEntry(
        path=page.path,
        kind=cast("PageKind", page.kind),
        name=page.name,
        title=_text(top.get("title")),
        company=company + ".md" if company else None,
        company_name=company_name(company, names.get(company + ".md")) if company else None,
        relationship=top.get("relationship"),
        colleague=bool(top.get("colleague")),
        pitch=bool(top.get("pitch")),
        left_out=_left_out(left_out),
        last_touch=_text(top.get("last_touch")),
        waiting_on_user=bool(top.get("waiting_on_user")),
        user_owes=sum(1 for owed in owes if owed.get("who") == "user"),
        labels=[str(label) for label in cast("list[object]", top.get("labels") or [])],
        updated=page.updated,
        tab=tab_of(top) if page.kind == "person" else None,
        emails=[str(h) for h in cast("list[object]", top.get("handles") or []) if "@" in str(h)],
        open_deal=open_deal,
        deal=deal,
        people=[PageLink(path=p, name=names.get(p)) for p in _paths(top.get("people"))]
        if page.kind in ("deal", "topic")
        else [],
        shown_on=shown_on,
    )


async def _pages(connection: RpcConnection, params: RolodexPagesParams) -> RolodexPagesResult:
    today = _users_day(connection)
    listing = await asyncio.to_thread(_listing, today, reach=params.reach > 0)
    connection.followers.follow(connection.outbox)
    if listing.head != pages.head():
        listing = _listing(today, reach=params.reach > 0)
    limit = max(1, min(params.limit, 200))
    if params.named is not None:
        base = rows = _named(listing.every, params.named)
        more = False
    elif params.words:
        found = pages.search(params.words, limit)
        hits = found.hits if found.every_word else []
        base = rows = [hit.page for hit in hits if hit.page.path in listing.on]
        more = False
    else:
        base = listing.every
        listed = listing.order(params.tab)
        rows = listed[params.skip : params.skip + limit]
        more = len(listed) > params.skip + limit
    reach = listing.within_reach() if params.reach > 0 and base is listing.every else []
    return RolodexPagesResult(
        pages=[listing.entry(page) for page in rows],
        more=more,
        counts=[
            TabCount(tab=tab, count=sum(1 for page in base if tab in listing.on[page.path]))
            for tab in LIST_TABS
        ],
        first_fill=first_fill_shown(connection.database, connection.devices),
        within_reach=reach[: params.reach],
        within_reach_count=len(reach),
    )


@dataclass
class _Listing:
    head: str | None
    every: list[IndexedPage]
    names: dict[str, str]
    deals: dict[str, OpenDeal]
    on: dict[str, list[ListTab]]
    # Each deal page's entry in its company page's deals.
    entries: dict[str, PageDeal]
    orders: dict[ListTab, list[IndexedPage]] = field(
        default_factory=dict[ListTab, list[IndexedPage]]
    )
    reach: list[ReachEntry] | None = None

    def order(self, tab: ListTab) -> list[IndexedPage]:
        if tab not in self.orders:
            self.orders[tab] = _in_order(tab, self.every, self.on, self.deals)
        return self.orders[tab]

    def within_reach(self) -> list[ReachEntry]:
        if self.reach is None:
            self.reach = _within_reach(self.every, self.names)
        return self.reach

    def entry(self, page: IndexedPage) -> RolodexPageEntry:
        deal, shown_on = self.deals.get(page.path), self.on[page.path]
        return page_entry(page, self.names, deal, shown_on, self.entries.get(page.path))


def _listing(today: date, *, reach: bool) -> _Listing:
    with pages.one_read():
        listing = _listing_at(str(paths.rolodex_dir()), pages.head(), today)
        if reach:
            listing.within_reach()
    return listing


@functools.lru_cache(maxsize=1)
def _listing_at(folder: str, head: str | None, today: date) -> _Listing:
    every = [page for page in pages.listed() if page.kind in SHOWN_KINDS]
    names = {page.path: page.name for page in every}
    entries = _deal_entries(every, every, names)
    deals = _open_deals(every, Listing(every))
    return _Listing(
        head=head,
        every=every,
        names=names,
        deals=deals,
        on={page.path: _shown_on(page, today, deals.get(page.path)) for page in every},
        entries=entries,
    )


def _users_day(connection: RpcConnection) -> date:
    zone = config.rep_timezone()
    now = connection.accounts.clock()
    return (now.astimezone(zone) if zone else now).date()


def _shown_on(page: IndexedPage, today: date, deal: OpenDeal | None) -> list[ListTab]:
    if page.kind in _OWN_LIST:
        return [_OWN_LIST[page.kind]]
    top = page.top
    tab = tab_of(top)
    owed = any(owed.get("who") == "user" for owed in _items(top, "owes"))
    waiting = bool(top.get("waiting_on_user"))
    relationship = top.get("relationship")
    on: set[str] = {tab} if tab else set()
    if top.get("colleague") and isinstance(relationship, str) and relationship in _WORK_TABS:
        on.add(_WORK_TABS[relationship])
    if not top.get("pitch"):
        on.add("all")
    if owed:
        on.add("owed")
    if _going_cold(top, tab, today):
        on.add("cold")
    if tab in _PIPELINE and (waiting or owed or deal is not None):
        on.add("pipeline")
    if waiting:
        on.add("waiting")
    return [each for each in LIST_TABS if each in on]


def _going_cold(top: Mapping[str, Any], tab: RolodexTab | None, today: date) -> bool:
    if tab not in _GOES_COLD or top.get("left_out"):
        return False
    quiet = _days_quiet(top, today)
    return quiet is not None and quiet >= _QUIET_DAYS


def _days_quiet(top: Mapping[str, Any], today: date) -> int | None:
    try:
        return (today - date.fromisoformat(str(top["last_touch"]))).days
    except (KeyError, ValueError):
        return None


def _in_order(
    tab: ListTab,
    every: list[IndexedPage],
    on: Mapping[str, list[ListTab]],
    deals: Mapping[str, OpenDeal],
) -> list[IndexedPage]:
    listed = sorted((page for page in every if tab in on[page.path]), key=_name_key)

    def waits(page: IndexedPage) -> bool:
        return bool(page.top.get("waiting_on_user"))

    def rolodex(page: IndexedPage) -> tuple[bool, bool, bool, str]:
        shown = on[page.path]
        touched = str(page.top.get("last_touch") or "")
        return ("owed" in shown, waits(page), "cold" in shown, touched)

    def board(page: IndexedPage) -> tuple[bool, float, str]:
        deal = deals.get(page.path)
        return (waits(page) or "owed" in on[page.path], deal.amount if deal else 0, page.updated)

    if tab == "waiting":
        return sorted(listed, key=lambda page: page.updated, reverse=True)
    return sorted(listed, key=board if tab == "pipeline" else rolodex, reverse=True)


def _name_key(page: IndexedPage) -> str:
    return page.name.casefold()


def _named(every: list[IndexedPage], named: list[str]) -> list[IndexedPage]:
    wanted = {guest.strip().casefold() for guest in named if guest.strip()}

    def theirs(page: IndexedPage) -> set[str]:
        handles = [str(h) for h in cast("list[object]", page.top.get("handles") or [])]
        said = {page.name, *handles, *(_address_name(h) for h in handles if "@" in h)}
        return {each.casefold() for each in said}

    found = [page for page in every if page.kind == "person" and theirs(page) & wanted]
    return sorted(found, key=_name_key)


def _address_name(address: str) -> str:
    local = address.split("@", 1)[0]
    return " ".join(word[:1].upper() + word[1:] for word in re.split(r"[._-]+", local) if word)


def first_fill_shown(database: sqlite3.Connection, devices: Devices | None) -> RolodexFirstFill:
    """How far the first fill has read, as the page list shows it."""
    fill = first_fill(database, devices)
    stopped = fill.stopped_by
    named = stopped is not None and any(
        each.provider == stopped.provider and each.id != stopped.id
        for each in list_connections(database)
    )
    return RolodexFirstFill(
        begun=fill.begun,
        done=fill.done,
        going_on=fill.going_on,
        reached_back_to=fill.reached_back_to.isoformat() if fill.reached_back_to else None,
        people_left=fill.people_left,
        stopped_by=(
            RolodexFillStopped(
                connection_id=stopped.id,
                app=stopped.app_name,
                account=stopped.address if named and stopped.address else None,
            )
            if stopped
            else None
        ),
    )


async def _page(connection: RpcConnection, params: RolodexPageParams) -> RolodexPageResult:
    connection.followers.follow(connection.outbox)
    with pages.one_read():
        path = params.path or (pages.page_for_handle(params.handle) if params.handle else None)
        if params.path is None and params.handle is None:
            raise RpcError(RpcErrorCode.INVALID_PARAMS, "a page's path or a handle is required")
        if path is None:
            return RolodexPageResult(page=None)
        if not is_page_path(path):
            raise RpcError(RpcErrorCode.INVALID_PARAMS, f"{path!r} is no page's path")
        page = pages.read(path)
        indexed = pages.indexed(path)
        if page is None or indexed is None or indexed.kind not in SHOWN_KINDS:
            return RolodexPageResult(page=None)
        every = pages.listed()
        names = {entry.path: entry.name for entry in every}
        links_out, links_in = pages.links(path)
        out = [p for p in links_out if kind_of_path(p) in SHOWN_KINDS]
        into = [p for p in links_in if kind_of_path(p) in SHOWN_KINDS]
        found_connections = rolodex_connections.connections_for(path, every)
        top = indexed.top
        _, body = split_page(page.text)
        shown = as_you(body, on_a_page=True)
        folded = sections(shown, cast("Kind", indexed.kind))
        overview = rolodex_overviews.fresh(page.text, top)
        listing = Listing(every)
        entries = _deal_entries([indexed], every, names)
        deal = _open_deals([indexed], listing).get(path)
    if overview is None:
        rolodex_overviews.ask(connection, path)
    today = _users_day(connection)
    previews: dict[str, str] = {}
    if overview is not None:
        previews = {heading.casefold(): line for heading, line in overview.sections.items()}
    owes = [_owed(owed, top, today) for owed in _items(top, "owes")]
    next_lapsed = _lapsed(top, None, today) and all(owed.lapsed for owed in owes)
    return RolodexPageResult(
        page=RolodexPage(
            entry=page_entry(
                indexed, names, deal, _shown_on(indexed, today, deal), entries.get(path)
            ),
            version=page.version,
            handles=list(page.top.handles) if page.top else [],
            website=_text(top.get("website")) if indexed.kind == "company" else None,
            domains=_texts(top.get("domains")) if indexed.kind == "company" else [],
            people=_people_of(indexed, listing),
            companies=[PageLink(path=p, name=names.get(p)) for p in _companies_of(indexed)],
            owes=owes,
            deals=[_deal(deal, names) for deal in _items(top, "deals")],
            body=body,
            shown_body=shown,
            links_to=[PageLink(path=p, name=names.get(p)) for p in out],
            linked_from=[PageLink(path=p, name=names.get(p)) for p in into],
            connections=[
                PageConnection(
                    kind=conn.kind,
                    via=[PageLink(path=p, name=names.get(p)) for p in conn.via],
                    reason=as_you(conn.reason, on_a_page=True) if conn.reason else None,
                )
                for conn in found_connections
            ],
            overview=_overview(overview, next_lapsed=next_lapsed),
            sections=[
                PageSection(
                    heading=each.heading,
                    preview=previews.get(each.heading.casefold()),
                    markdown=each.markdown,
                )
                for each in folded
            ],
        )
    )


def _texts(value: object) -> list[str]:
    return [str(each) for each in cast("list[object]", value)] if isinstance(value, list) else []


def _people_of(page: IndexedPage, listing: Listing) -> list[PagePerson]:
    if page.kind == "person":
        return []
    if page.kind == "company":
        people = rolodex_people.company_people(page, listing)
    else:
        listed = pages.indexed_at(_paths(page.top.get("people")))
        people = sorted(listed.values(), key=_name_key)
    return [
        PagePerson(
            path=person.path,
            name=person.name,
            title=_text(person.top.get("title")),
            handle=rolodex_people.first_address(person),
        )
        for person in people
    ]


def _companies_of(page: IndexedPage) -> list[str]:
    if page.kind == "topic":
        return _paths(page.top.get("companies"))
    return _paths([page.top.get("company")]) if page.kind == "deal" else []


def _paths(links: object) -> list[str]:
    given = cast("list[object]", links) if isinstance(links, list) else []
    return [f"{link}.md" for link in given if isinstance(link, str)]


def _deal_entries(
    shown: list[IndexedPage], companies: list[IndexedPage], names: Mapping[str, str]
) -> dict[str, PageDeal]:
    tops = {page.path: page.top for page in companies if page.kind == "company"}
    found: dict[str, PageDeal] = {}
    for page in shown:
        if page.kind != "deal":
            continue
        company = tops.get(f"{page.top.get('company')}.md")
        if entry := entry_named(company, str(page.top.get("deal", "")).strip()):
            found[page.path] = _deal(entry, names)
    return found


def _open_deal(deal: Deal, listing: Listing) -> OpenDeal:
    """`deal` as a row carries it, last in touch by `rolodex_people.last_in_touch`."""
    touched = rolodex_people.last_in_touch(deal, listing)
    return OpenDeal(
        name=deal.name,
        amount=deal.amount or 0,
        currency=deal.currency or "",
        stage=deal.stage,
        close=deal.close.isoformat() if deal.close else None,
        last_touch=touched[1].isoformat() if touched else None,
    )


def _overview(overview: Overview | None, *, next_lapsed: bool) -> PageOverview | None:
    if overview is None or overview.says_nothing:
        return None
    return PageOverview(
        who=as_you(overview.who, on_a_page=True),
        standing=[
            PageStanding(move=p.move, text=as_you(p.text, on_a_page=True))
            for p in overview.standing
        ],
        next=as_you(overview.next, on_a_page=True) if overview.next and not next_lapsed else None,
        written=overview.written,
    )


async def _source(connection: RpcConnection, params: RolodexSourceParams) -> RolodexSourceResult:
    if not params.path.startswith("raw/"):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"{params.path!r} is no source note's path")
    try:
        note = pages.read(params.path)
    except Refused as refused:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(refused)) from refused
    shown = as_you(split_page(note.text)[1], on_a_page=True) if note else None
    return RolodexSourceResult(text=shown)


async def _history(connection: RpcConnection, params: RolodexHistoryParams) -> RolodexHistoryResult:
    skip = max(0, params.skip)
    try:
        commits = rolodex_history.history(params.path, skip + max(1, min(params.limit, 200)))
    except Refused as refused:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(refused)) from refused
    return RolodexHistoryResult(changes=[_change(commit) for commit in commits[skip:]])


async def _undo(connection: RpcConnection, params: RolodexUndoParams) -> RolodexUndoResult:
    before = rolodex_people.deals()
    try:
        commit = rolodex_history.undo(
            params.change, by="user", why=_UNDO_WORDS, users_word=_UNDO_WORDS
        )
    except Refused as refused:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, refused.to_user or _UNDO_REFUSED) from refused
    card_worth.undone_in_history(connection.database, params.change)
    figures_off(
        connection.accounts,
        connection.database,
        before,
        now=connection.accounts.clock().timestamp(),
    )
    if ask := rolodex_history.ask_of(params.change):
        await close_undone(
            connection.agent,
            connection.accounts,
            connection.database,
            ask,
            closer="",
            now=connection.accounts.clock().timestamp(),
        )
    after_the_answer(connection.followers.check)
    return RolodexUndoResult(change=_change(commit))


def _open_deals(rows: list[IndexedPage], listing: Listing) -> dict[str, OpenDeal]:
    """The open deal with an amount each of `rows` carries: a person's largest (one naming them,
    else their company's), a deal page's own (the entry linking it). Each is last in touch by
    `rolodex_people.last_in_touch`."""
    naming: dict[str, list[Deal]] = defaultdict(list)
    at_company: dict[str, list[Deal]] = defaultdict(list)
    linked: dict[str, Deal] = {}
    for deal in listing.deals:
        if not (deal.open and deal.amount and deal.currency):
            continue
        for person in deal.people:
            naming[person].append(deal)
        at_company[deal.company].append(deal)
        if deal.page:
            linked[deal.page] = deal
    made: dict[str, OpenDeal] = {}
    found: dict[str, OpenDeal] = {}
    for page in rows:
        company = page.top.get("company")
        theirs: list[Deal] | None = None
        if page.path in linked:
            theirs = [linked[page.path]]
        elif page.kind == "person":
            theirs = naming.get(page.path) or (
                at_company.get(f"{company}.md") if isinstance(company, str) else None
            )
        if theirs:
            best = max(theirs, key=lambda d: d.amount or 0)
            if best.key not in made:
                made[best.key] = _open_deal(best, listing)
            found[page.path] = made[best.key]
    return found


def _within_reach(every: list[IndexedPage], names: Mapping[str, str]) -> list[ReachEntry]:
    people = {page.path: page for page in every if page.kind == "person"}
    touched = {path for path, page in people.items() if rolodex_people.in_touch(page)}
    tied = pages.ties()
    reach: list[ReachEntry] = []
    for path, page in people.items():
        if path in touched or page.top.get("pitch") or page.top.get("left_out"):
            continue
        if page.top.get("relationship") == "not_needed":
            continue
        via = sorted(tied.get(path, set()) & touched)
        if via:
            reach.append(
                ReachEntry(
                    page=PageLink(path=path, name=names.get(path)),
                    via=[PageLink(path=p, name=names.get(p)) for p in via],
                )
            )
    return sorted(reach, key=lambda entry: (-len(entry.via), entry.page.name or ""))


async def _upload_csv(
    connection: RpcConnection, params: RolodexUploadCsvParams
) -> RolodexUploadCsvResult:
    upload = _saved(connection, params.name, params.text, "csv", continues=False)
    return RolodexUploadCsvResult(rows=rolodex_uploads.rows(upload))


async def _upload_linkedin(
    connection: RpcConnection, params: RolodexUploadLinkedinParams
) -> RolodexUploadLinkedinResult:
    before = rolodex_uploads.last_linkedin() if params.continues else None
    held = rolodex_uploads.rows(before) if before else 0
    upload = _saved(connection, params.name, params.text, "linkedin", continues=params.continues)
    return RolodexUploadLinkedinResult(connections=max(rolodex_uploads.rows(upload) - held, 0))


async def _linkedin_file(
    connection: RpcConnection, params: RolodexLinkedinFileParams
) -> RolodexLinkedinFileResult:
    last = rolodex_uploads.last_linkedin()
    if last is None:
        return RolodexLinkedinFileResult(read_at=None, connections=0, stale=False)
    now = connection.accounts.clock().timestamp()
    return RolodexLinkedinFileResult(
        read_at=last.at, connections=rolodex_uploads.rows(last), stale=now - last.at > _STALE_AFTER
    )


def _saved(
    connection: RpcConnection, name: str, text: str, kind: UploadKind, *, continues: bool
) -> rolodex_uploads.Upload:
    try:
        return rolodex_uploads.save(
            name, text, kind=kind, continues=continues, now=connection.accounts.clock().timestamp()
        )
    except ValueError as refused:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(refused)) from refused


def _change(commit: Commit) -> RolodexChange:
    return RolodexChange(
        id=commit.id,
        at=commit.at,
        by="user" if commit.by == "user" else "atlas",
        why=as_you(commit.why, on_a_page=True),
        paths=list(commit.paths),
    )


def _owed(owed: Mapping[str, Any], top: Mapping[str, Any], today: date) -> PageOwed:
    due = _text(owed.get("due"))
    return PageOwed(
        who="user" if owed.get("who") == "user" else "them",
        what=str(owed.get("what", "")),
        due=due,
        lapsed=_lapsed(top, due, today),
    )


def _due_date(due: str | None) -> date | None:
    if not due:
        return None
    try:
        return date.fromisoformat(due)
    except ValueError:
        try:
            return datetime.fromisoformat(due).date()
        except ValueError:
            return None


def _lapsed(top: Mapping[str, Any], due: str | None, today: date) -> bool:
    """A step has lapsed after `_LAPSED_DAYS` with nothing between them, unless its due date is
    still ahead: no longer pushed as next, only picking the thread back up."""
    quiet = _days_quiet(top, today)
    due_on = _due_date(due)
    ahead = due_on is not None and due_on >= today
    return quiet is not None and quiet >= _LAPSED_DAYS and not ahead


def _deal(deal: Mapping[str, Any], names: Mapping[str, str]) -> PageDeal:
    people = [str(p) + ".md" for p in cast("list[object]", deal.get("people") or [])]
    amount = deal.get("amount")
    return PageDeal(
        name=str(deal.get("name", "")),
        stage=str(deal.get("stage", "")),
        crm_stage=_text(deal.get("crm_stage")),
        amount=float(amount) if isinstance(amount, int | float) else None,
        currency=_text(deal.get("currency")),
        close=_text(deal.get("close")),
        people=[PageLink(path=p, name=names.get(p)) for p in people],
        page=f"{deal['page']}.md" if isinstance(deal.get("page"), str) else None,
    )


def _left_out(value: object) -> LeftOutBy | None:
    by = cast("Mapping[str, object]", value).get("by") if isinstance(value, dict) else None
    return "them" if by == "them" else "user" if by == "user" else None


def _items(top: Mapping[str, Any], key: str) -> list[Mapping[str, Any]]:
    return cast("list[Mapping[str, Any]]", top.get(key) or [])


def _text(value: object) -> str | None:
    return None if value is None else str(value)


async def _create(connection: RpcConnection, params: RolodexCreateParams) -> RolodexCreateResult:
    """Create a person or company page directly in the Rolodex with validated frontmatter."""
    path, commit = rolodex_manage.create_page(params, _users_day(connection))
    after_the_answer(connection.followers.check)
    return RolodexCreateResult(path=path, change=_change(commit))


async def _merge(connection: RpcConnection, params: RolodexMergeParams) -> RolodexMergeResult:
    """Merge a duplicate Rolodex page into the kept page atomically, rewriting incoming links."""
    rewritten, commit = rolodex_manage.merge_pages(params, _users_day(connection))
    after_the_answer(connection.followers.check)
    return RolodexMergeResult(
        path=params.keep_path,
        merged=params.merge_path,
        rewritten=rewritten,
        change=_change(commit),
    )


ROLODEX_PAGE_ANSWERS = (
    rpc(
        "rolodex.pages",
        _pages,
        "A screen of the Rolodex's pages from their top blocks: `limit` (1 to 200) of one"
        " list's rows past `skip` in its order, or those holding every word (best first),"
        " or the people a calendar's guests are; each with the lists it shows on, every"
        " list's count, the first `reach` of Within reach, and how far the first fill has"
        " got. The client follows rolodex.changed from then on.",
    ),
    rpc(
        "rolodex.page",
        _page,
        "One page whole, by its path or a handle on it (an email address or phone): what"
        " its top block holds, the markdown Atlas wrote below it, and the pages it links to"
        " and that link to it. Null when no page is there; a path that is no page's is"
        " refused (invalid params).",
    ),
    rpc(
        "rolodex.source",
        _source,
        "One source note's markdown (raw/…): what Atlas used of an email, meeting, document"
        " or message. Null when there is none.",
    ),
    rpc(
        "rolodex.history",
        _history,
        "The Rolodex's changes, newest first, or one file's: who made each (Atlas or the"
        " user), why, when and which files; `limit` of them (1 to 200) after the newest"
        " `skip`.",
    ),
    rpc(
        "rolodex.undo",
        _undo,
        "The user undoes a change: every file it changed is put back, as a change of the"
        " user's. Refused (invalid params) when a later change touched the same files, or"
        " for a change History doesn't hold. rolodex.changed follows the answer.",
    ),
    rpc(
        "rolodex.upload_csv",
        _upload_csv,
        "A CSV export from any CRM, as text with its header row (up to 5 MB): kept for a"
        " Rolodex reading, which starts as soon as none is at work and writes the people,"
        " companies and deals it names onto pages. Answers how many rows it holds. An empty"
        " or too large file is refused (invalid params, in the user's words).",
    ),
    rpc(
        "rolodex.upload_linkedin",
        _upload_linkedin,
        "LinkedIn's Connections.csv, or a part of it with its header (each part after the"
        " first continues the file): kept for a Rolodex reading, which writes each"
        " connection onto pages (below the person's own words; a newer file shows who"
        " moved). Answers how many connections the part holds. An empty or too large part"
        " is refused (invalid params, in the user's words).",
    ),
    rpc(
        "rolodex.linkedin_file",
        _linkedin_file,
        "The last LinkedIn connections file handed in: when, about how many connections it"
        " held, and whether it is over three months old.",
    ),
    rpc("rolodex.create", _create),
    rpc("rolodex.merge", _merge),
)
