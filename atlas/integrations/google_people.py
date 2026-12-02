"""Google Contacts (the People API): the rep's contacts, the people they've emailed, and their
company's directory, searched at once, Google's search warmed up first."""

import asyncio
from typing import Any, NamedTuple

import httpx

from atlas.integrations.contact_types import Contact, PeopleFound
from atlas.integrations.errors import ProviderError, provider_error

type Json = dict[str, Any]

_BASE = "https://people.googleapis.com/v1"
_MASK = "names,emailAddresses,phoneNumbers,organizations"
_DIRECTORY = "/people:searchDirectoryPeople"


class _Source(NamedTuple):
    """A place Google keeps people: its name on a contact, its path, what it is asked for, and its
    name for the rep."""

    name: str
    path: str
    params: Json
    named: str


_SOURCES = (
    _Source("contacts", "/people:searchContacts", {"readMask": _MASK}, "contacts"),
    _Source(
        "emailed",
        "/otherContacts:search",
        {"readMask": "names,emailAddresses,phoneNumbers"},
        "people emailed",
    ),
    _Source(
        "directory",
        _DIRECTORY,
        {"readMask": _MASK, "sources": "DIRECTORY_SOURCE_TYPE_DOMAIN_PROFILE"},
        "directory",
    ),
)
# A source's refusals that leave the others answering, the source named as a problem.
_ONE_SOURCES = frozenset({"failed", "not_found", "not_allowed"})


async def warm_up(http: httpx.AsyncClient, access_token: str) -> None:
    """Search contacts and people emailed with an empty query, which brings Google's cache of
    them up to date: "Before searching, clients should send a warmup request with an empty query
    to update the cache" (people.searchContacts). A source that refuses is left for the search to
    name. Raises ProviderError for a refused token or a busy Google."""
    await asyncio.gather(
        *(
            _answered(
                http, access_token, source.path, {"query": "", "pageSize": 1, **source.params}
            )
            for source in _SOURCES
            if source.path != _DIRECTORY
        )
    )


class Searched(NamedTuple):
    """The people a search found, and whether the account has a directory: False once Google
    said it has none (a personal account), so the next search leaves it out."""

    found: PeopleFound
    directory: bool


async def search(
    http: httpx.AsyncClient, access_token: str, query: str, *, limit: int, directory: bool = True
) -> Searched:
    """Contacts, then people emailed, then the directory (unless `directory` is False), each
    matching `query`; a source that refuses is named in `problems` (a personal account has no
    directory, which is no problem). Raises ProviderError for a refused token or a busy
    Google."""
    sources = [s for s in _SOURCES if directory or s.path != _DIRECTORY]
    found = await asyncio.gather(
        *(
            _answered(
                http,
                access_token,
                source.path,
                {"query": query, "pageSize": limit, **source.params},
            )
            for source in sources
        )
    )
    contacts = [
        _contact(person, source.name)
        for source, people in zip(sources, found, strict=True)
        if isinstance(people, list)
        for person in people
    ]
    problems = [
        f"{source.named}: {people}"
        for source, people in zip(sources, found, strict=True)
        if isinstance(people, ProviderError)
    ]
    return Searched(PeopleFound(contacts, problems), directory and None not in found)


async def _answered(
    http: httpx.AsyncClient, access_token: str, path: str, params: Json
) -> list[Json] | ProviderError | None:
    """The people a source found, the refusal that leaves the other sources answering, or None
    for the directory of an account that has none."""
    response = await http.get(
        _BASE + path, params=params, headers={"Authorization": f"Bearer {access_token}"}
    )
    if path == _DIRECTORY and response.status_code == 400:
        # A personal account has no directory: Google refuses its search as a bad request.
        return None
    if response.is_error:
        error = provider_error("Google", response)
        if error.kind not in _ONE_SOURCES:
            raise error
        return error
    answer: Json = response.json()
    if "people" in answer:
        return list(answer["people"])
    return [result["person"] for result in answer.get("results", []) if "person" in result]


def _contact(person: Json, source: str) -> Contact:
    names: list[Json] = person.get("names", [])
    organizations: list[Json] = person.get("organizations", [])
    return Contact(
        name=str(names[0].get("displayName", "")) if names else "",
        emails=[str(e["value"]) for e in person.get("emailAddresses", []) if e.get("value")],
        phones=[str(p["value"]) for p in person.get("phoneNumbers", []) if p.get("value")],
        organization=str(organizations[0].get("name", "")) if organizations else "",
        title=str(organizations[0].get("title", "")) if organizations else "",
        source=source,
    )
