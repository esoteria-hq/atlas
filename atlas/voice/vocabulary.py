"""The user's own words for speech to text, most relevant first. Only names leave it, never an
address, a handle or anything a page says."""

import re
from collections.abc import Iterable, Mapping
from contextlib import closing
from typing import Any, cast

from atlas import config
from atlas.store import db, rolodex_pages
from atlas.store.connections import list_connections
from atlas.store.rolodex_page_index import IndexedPage

_NOT_A_NAME = re.compile(r"[@/]|^[\w-]+(\.[\w-]+)+$")


class UserVocabulary:
    """Called once a take; reads the connections each time (one small query) and the Rolodex's
    index only when it changed since the last call. Never makes the Rolodex's folder."""

    def __init__(self) -> None:
        self._rolodex_head: str | None = None
        self._rolodex_names: tuple[str, ...] = ()

    def __call__(self) -> tuple[str, ...]:
        return _distinct([*_account_names(), *self._rolodex()])

    def _rolodex(self) -> tuple[str, ...]:
        if not rolodex_pages.made():
            return ()
        head = rolodex_pages.head()
        if head != self._rolodex_head:
            self._rolodex_names = _rolodex_names(rolodex_pages.listed())
            self._rolodex_head = head
        return self._rolodex_names


def meeting_words(meeting: Mapping[str, Any]) -> tuple[str, ...]:
    """The names said in `meeting` (a kept meeting's snapshot), most likely first: its people with
    their companies, the user's keyterms and account names, then the attendees' colleagues. Opens
    the Rolodex once, and never makes its folder."""
    attendees = cast(list[object], meeting.get("attendees") or [])
    addresses = [str(meeting.get("organizer") or ""), *(str(each) for each in attendees)]
    with rolodex_pages.one_read():
        people = _attending(addresses) if rolodex_pages.made() else []
        colleagues = _colleagues(people) if people else []
    return _distinct(
        [
            *(name for page, company in people for name in (page.name, company)),
            *config.voice_keyterms(),
            *_account_names(),
            *colleagues,
        ]
    )


def _attending(addresses: Iterable[str]) -> list[tuple[IndexedPage, str]]:
    found: list[tuple[IndexedPage, str]] = []
    for address in addresses:
        path = rolodex_pages.page_for_handle(address) if address else None
        page = rolodex_pages.indexed(path) if path else None
        if page is None or page.kind != "person" or page.top.get("left_out"):
            continue
        works_at = page.top.get("company")
        company = rolodex_pages.indexed(f"{works_at}.md") if works_at else None
        found.append((page, company.name if company else ""))
    return found


def _colleagues(people: list[tuple[IndexedPage, str]]) -> list[str]:
    companies = {page.top.get("company") for page, _ in people} - {None, ""}
    there = [
        page
        for page in rolodex_pages.listed("person")
        if page.top.get("company") in companies and not page.top.get("left_out")
    ]
    there.sort(key=lambda page: page.updated, reverse=True)
    there.sort(key=lambda page: str(page.top.get("last_touch") or ""), reverse=True)
    return [page.name for page in there]


def _account_names() -> list[str]:
    with closing(db.connect()) as database:
        connections = list_connections(database)
    names: list[str] = []
    for connection in connections:
        names.append(connection.name)
        if connection.workspace:
            names.append(connection.workspace.name)
        if connection.crm:
            names.append(connection.crm.name)
    return names


def _rolodex_names(pages: list[IndexedPage]) -> tuple[str, ...]:
    companies = {page.path.removesuffix(".md"): page for page in pages if page.kind == "company"}
    people = [page for page in pages if page.kind == "person" and not page.top.get("left_out")]
    people.sort(key=lambda page: page.updated, reverse=True)
    people.sort(key=lambda page: str(page.top.get("last_touch") or ""), reverse=True)
    names: list[str] = []
    for page in people:
        names.append(page.name)
        works_at = companies.get(str(page.top.get("company") or ""))
        if works_at:
            names.append(works_at.name)
    rest = sorted(companies.values(), key=lambda page: page.updated, reverse=True)
    names += [page.name for page in rest]
    return _distinct(names)


def _distinct(names: Iterable[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    kept: list[str] = []
    for name in names:
        name = " ".join(name.split())
        if not name or _NOT_A_NAME.search(name) or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        kept.append(name)
    return tuple(kept)
