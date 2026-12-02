"""The pretend People API: an account's people (its contacts, the people it emailed and its
company's directory) and how Google searches them. `FakeGoogle` serves it; tests fill it.

    fake.contacts(address).append(Person("Priya Rao", ["priya@acme.com"]))
    fake.people(address).refuse("other", 403, "insufficientPermissions")

Contacts and people emailed are searched in Google's cache of them, which only a search with an
empty query brings up to date: "Before searching, clients should send a warmup request with an
empty query to update the cache"
(https://developers.google.com/people/api/rest/v1/people/searchContacts). So until a warm-up a
search finds no one, and after it, the people as they were then. The directory needs no warm-up.
A source refused answers its status and reason to every search of it."""

from dataclasses import dataclass, field
from typing import Any

import httpx

from tests.fakes.google_data import Person, person_json

type Json = dict[str, Any]

_SOURCES = {
    "/v1/people:searchContacts": "contacts",
    "/v1/otherContacts:search": "other",
    "/v1/people:searchDirectoryPeople": "directory",
}


@dataclass
class PeopleBox:
    """One account's people, Google's cache of each source as of its last warm-up, and the
    sources that refuse every search, by status and reason."""

    people: list[Person] = field(default_factory=list[Person])
    cached: dict[str, list[Person]] = field(default_factory=dict[str, list[Person]])
    refused: dict[str, tuple[int, str]] = field(default_factory=dict[str, tuple[int, str]])

    def refuse(self, source: str, status: int, reason: str) -> None:
        """Every search of `source` (contacts, other or directory) fails so."""
        self.refused[source] = (status, reason)


def people_answer(box: PeopleBox, path: str, params: httpx.QueryParams) -> httpx.Response:
    """Google's answer to a search of the account's people at `path`."""
    source = _SOURCES.get(path)
    if source is None:
        return _error(404, "NOT_FOUND", f"The fake has no people path {path}.")
    if source in box.refused:
        status, reason = box.refused[source]
        return _error(status, reason, "The caller does not have permission")
    query = params.get("query", "").lower()
    if source == "directory":
        found = [person_json(p) for p in _matching(box.people, source, query)]
        return httpx.Response(200, json={"people": found})
    if not query:
        box.cached[source] = [p for p in box.people if p.source == source]
        return httpx.Response(200, json={})
    found = [person_json(p) for p in _matching(box.cached.get(source, []), source, query)]
    return httpx.Response(200, json={"results": [{"person": p} for p in found]})


def _matching(people: list[Person], source: str, query: str) -> list[Person]:
    return [
        person
        for person in people
        if person.source == source
        and (query in person.name.lower() or any(query in e.lower() for e in person.emails))
    ]


def _error(status: int, reason: str, message: str) -> httpx.Response:
    body = {"error": {"code": status, "message": message, "errors": [{"reason": reason}]}}
    return httpx.Response(status, json=body)
