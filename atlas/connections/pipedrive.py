"""Pipedrive's clients: reading the rep's Pipedrive into the Rolodex (`crm_reading`, its deals
from the list of live deals and the list of archived ones in turn, its persons searched by words
for a live lookup too), changing a deal or person the rep approved a change to (`crm_changing`,
an archived deal refused as read-only), and none of the kinds email, calendars, files, people
and Slack go through. Every request goes to the CRM account's address and keeps within
Pipedrive's limits (`pipedrive.LIMITS`) before it goes (`_paced`)."""

from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from atlas.connections.clients import Clients, Line, crm_address
from atlas.integrations import (
    crm_contacts,
    crm_lists,
    pipedrive,
    pipedrive_changes,
    pipedrive_records,
)
from atlas.integrations.crm_types import (
    CrmEditable,
    CrmField,
    CrmKind,
    CrmObject,
    CrmPage,
    CrmPerson,
    CrmRecord,
    ReadIn,
)
from atlas.integrations.errors import ProviderError
from atlas.integrations.pipedrive import ListPage, Stage

# The most organizations a lookup by words lists the people of: the best few Pipedrive finds.
_ORGANIZATIONS = 5


class _PipedriveReading:
    @property
    def objects(self) -> tuple[CrmObject, ...]:
        return pipedrive_records.OBJECTS

    async def page(
        self,
        line: Line,
        object: CrmObject,
        *,
        rep: str,
        since: float,
        until: float | None,
        newest_first: bool,
        cursor: str | None,
        on: ReadIn,
    ) -> CrmPage:
        http, address, name = line.http, crm_address(line, "Pipedrive"), object.name
        owner = rep if name in pipedrive_records.OWNED else None

        async def listed(archived: bool, after: str | None) -> tuple[list[CrmRecord], str | None]:
            found = await _paced(
                line,
                "read",
                lambda auth: pipedrive.changed(
                    http,
                    auth,
                    address,
                    name,
                    since=since,
                    until=until,
                    newest_first=newest_first,
                    owner=owner,
                    cursor=after,
                    archived=archived,
                ),
            )
            return await _records(line, address, object, found.records, rep=rep), found.next

        if name == "notes":
            found = await _notes(line, address, since, until, newest_first, int(cursor or 0))
            return CrmPage(
                await _records(line, address, object, found.records, rep=rep), found.next
            )
        if name not in pipedrive.ARCHIVED:
            return CrmPage(*await listed(False, cursor))
        if cursor is not None and not cursor.startswith("{"):
            cursor = crm_lists.first_at(2, cursor)
        top = until if until is not None else line.now()
        return await crm_lists.in_turn(2, cursor, lambda at, after: listed(at == 1, after), top=top)

    async def records(
        self, line: Line, kind: CrmKind, ids: list[str], *, rep: str
    ) -> list[CrmRecord]:
        name = pipedrive_records.BY_KIND[kind]
        object = next(o for o in pipedrive_records.OBJECTS if o.name == name)
        http, address = line.http, crm_address(line, "Pipedrive")
        found = await _paced(
            line, "read", lambda auth: pipedrive.by_ids(http, auth, address, name, ids)
        )
        return await _records(line, address, object, found, rep=rep)

    async def search(
        self, line: Line, words: str, *, rep: str, limit: int
    ) -> list[tuple[CrmObject, CrmPerson]]:
        term = " ".join(words.split())
        if len(term) < pipedrive.SEARCH_SHORTEST:
            return []
        http, address = line.http, crm_address(line, "Pipedrive")
        found = await _paced(
            line,
            pipedrive.SEARCH,
            lambda auth: pipedrive.search_persons(http, auth, address, term, limit=limit),
        )
        people = {f.id: f for f in (pipedrive_records.searched(f, rep=rep) for f in found)}
        if len(people) < limit:
            for person in await _at_organizations(line, address, term, rep=rep, limit=limit):
                people.setdefault(person.id, person)
        persons = next(o for o in pipedrive_records.OBJECTS if o.kind == "person")
        return [(persons, person) for person in list(people.values())[:limit]]


class _PipedriveChanging:
    async def find_by_email(self, line: Line, email: str) -> list[tuple[str, str]]:
        address = crm_address(line, "Pipedrive")
        found = await _paced(
            line,
            pipedrive.SEARCH,
            lambda auth: pipedrive.persons_by_email(line.http, auth, address, email),
        )
        return [("person", identifier) for identifier in found]

    async def create_person(
        self, line: Line, fields: Mapping[str, str], *, rep: str
    ) -> tuple[str, str]:
        body = crm_contacts.fields("pipedrive", fields, rep)
        address = crm_address(line, "Pipedrive")
        identifier = await _paced(
            line, "write", lambda auth: pipedrive.create_person(line.http, auth, address, body)
        )
        return "person", identifier

    async def read(self, line: Line, word: str, crm_id: str, *, rep: str) -> CrmEditable:
        object, http = pipedrive_changes.object_of(word), line.http
        address = crm_address(line, "Pipedrive")
        found = await _paced(
            line,
            "read",
            lambda auth: pipedrive.by_ids(http, auth, address, object.name, [crm_id]),
        )
        if not found and object.name in pipedrive.ARCHIVED:
            archived = await _paced(
                line,
                "read",
                lambda auth: pipedrive.by_ids(
                    http, auth, address, object.name, [crm_id], archived=True
                ),
            )
            if archived:
                name = str(archived[0].get("title") or f"{word} {crm_id}")
                raise ProviderError(
                    "failed",
                    f"{name} is archived in Pipedrive, which keeps an archived {word} as it is:"
                    " restore it there first to change it.",
                )
        if not found:
            raise ProviderError("not_found", f"Pipedrive has no {word} {crm_id} any more.")
        stages: dict[str, Stage] = {}
        if object.kind == "deal":
            stages = await _paced(
                line, "read", lambda auth: pipedrive.deal_stages(http, auth, address)
            )
        owner, owner_name = pipedrive_changes.owner(found[0]), ""
        if owner and owner != rep:
            owner_name = await _paced(
                line, "read", lambda auth: pipedrive.user_name(http, auth, address, owner)
            )
        return pipedrive_changes.editable(
            object, found[0], rep=rep, stages=stages, owner_name=owner_name
        )

    async def write(self, line: Line, record: CrmEditable, values: Mapping[CrmField, str]) -> None:
        http, address = line.http, crm_address(line, "Pipedrive")
        name = pipedrive_changes.object_of(record.word).name
        body = pipedrive_changes.body(record, dict(values))
        await _paced(
            line,
            "write",
            lambda auth: pipedrive.update(http, auth, address, name, record.record.id, body),
        )

    async def add_note(self, line: Line, record: CrmEditable, words: str, *, rep: str) -> str:
        http, address = line.http, crm_address(line, "Pipedrive")
        body = pipedrive_changes.note(record, words)
        return await _paced(
            line, "write", lambda auth: pipedrive.add_note(http, auth, address, body)
        )


async def _notes(
    line: Line, address: str, since: float, until: float | None, newest_first: bool, start: int
) -> ListPage:
    """A first read's page of notes, newest first; or what changed since, oldest first."""
    http = line.http
    if newest_first:
        return await _paced(
            line,
            "read",
            lambda auth: pipedrive.notes_back(
                http, auth, address, since=since, until=until, start=start
            ),
        )
    return await _paced(
        line,
        "read",
        lambda auth: pipedrive.notes_since(http, auth, address, since=since, start=start),
    )


async def _at_organizations(
    line: Line, address: str, term: str, *, rep: str, limit: int
) -> list[CrmPerson]:
    """The people of the organizations Pipedrive's search finds by `term` in their names, the
    best few first, at most `limit`: its persons search never reads an organization's name."""
    http = line.http
    organizations = await _paced(
        line,
        pipedrive.SEARCH,
        lambda auth: pipedrive.search_organizations(
            http, auth, address, term, limit=_ORGANIZATIONS
        ),
    )
    people: list[CrmPerson] = []
    for organization in organizations:
        if len(people) >= limit:
            break
        org_id, company = str(organization.get("id") or ""), str(organization.get("name") or "")
        listed = await _paced(
            line,
            "read",
            lambda auth, at=org_id: pipedrive.persons_at(http, auth, address, at, limit=limit),
        )
        people += [pipedrive_records.at_organization(f, company, rep=rep) for f in listed]
    return people


async def _records(
    line: Line, address: str, object: CrmObject, found: list[dict[str, Any]], *, rep: str
) -> list[CrmRecord]:
    """Pipedrive's records of `object` as every CRM's are read, with the pipelines' stages read
    beside a page of deals."""
    stages: dict[str, Stage] = {}
    if object.kind == "deal" and found:
        http = line.http
        stages = await _paced(line, "read", lambda auth: pipedrive.deal_stages(http, auth, address))
    read = (pipedrive_records.record(object, f, rep=rep, stages=stages) for f in found)
    return [record for record in read if record is not None]


async def _paced[T](line: Line, kind: str, request: Callable[[pipedrive.Auth], Awaitable[T]]) -> T:
    """`request` made with the headers carrying a fresh token, once a request of `kind` keeps
    within Pipedrive's limits."""
    await line.keep_within(pipedrive.LIMITS, kind)
    return await line.call(lambda token: request(line.presents(token)))


CLIENTS = Clients(
    products={"crm": "Pipedrive"},
    crm_reading=_PipedriveReading(),
    crm_changing=_PipedriveChanging(),
)
