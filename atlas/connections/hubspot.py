"""HubSpot's clients: reading the rep's HubSpot into the Rolodex (`crm_reading`, its contacts
searched by words for a live lookup too), changing a deal or contact the rep approved a change to
(`crm_changing`), and none of the kinds email, calendars, files, people and Slack go through.
Every request keeps within HubSpot's limits (`hubspot.LIMITS`) before it goes (`_paced`)."""

from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, tzinfo
from typing import Any

from atlas.connections.clients import Clients, Line
from atlas.integrations import crm_contacts, crm_lists, hubspot, hubspot_changes, hubspot_records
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
from atlas.integrations.hubspot import PipelineStage, Window
from atlas.integrations.hubspot_records import Associated


class _HubSpotReading:
    @property
    def objects(self) -> tuple[CrmObject, ...]:
        return hubspot_records.OBJECTS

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
        name = object.name
        owner = rep if name in hubspot_records.OWNED else None

        async def searched(
            after: str | None, associated: tuple[tuple[str, tuple[str, ...]], ...]
        ) -> tuple[list[CrmRecord], str | None]:
            window = (
                Window.from_cursor(after)
                if after is not None
                else Window(
                    since=int(since * 1000),
                    until=int(until * 1000) if until is not None else None,
                    newest_first=newest_first,
                )
            )
            found = await _paced(
                line,
                hubspot.SEARCH,
                lambda token: hubspot.search(
                    line.http,
                    token,
                    name,
                    window,
                    modified=hubspot_records.MODIFIED[name],
                    properties=hubspot_records.PROPERTIES[name],
                    owner=owner,
                    on=associated,
                ),
            )
            records = await _records(line, object, found.results, rep=rep)
            return records, found.next.cursor if found.next is not None else None

        if name not in hubspot_records.ON_RECORDS:
            return CrmPage(*await searched(cursor, ()))
        lists = hubspot_records.lists_on(on)
        top = until if until is not None else line.now()
        return await crm_lists.in_turn(
            len(lists), cursor, lambda at, after: searched(after, lists[at]), top=top
        )

    async def records(
        self, line: Line, kind: CrmKind, ids: list[str], *, rep: str
    ) -> list[CrmRecord]:
        name = hubspot_records.BY_KIND[kind]
        object = next(o for o in hubspot_records.OBJECTS if o.name == name)
        found = await _paced(
            line,
            "read",
            lambda token: hubspot.batch_read(
                line.http, token, name, ids, properties=hubspot_records.PROPERTIES[name]
            ),
        )
        return await _records(line, object, found, rep=rep)

    async def search(
        self, line: Line, words: str, *, rep: str, limit: int
    ) -> list[tuple[CrmObject, CrmPerson]]:
        object = next(o for o in hubspot_records.OBJECTS if o.kind == "person")
        found = await _paced(
            line,
            hubspot.SEARCH,
            lambda token: hubspot.search_words(
                line.http,
                token,
                object.name,
                words,
                modified=hubspot_records.MODIFIED[object.name],
                properties=hubspot_records.PROPERTIES[object.name],
                limit=limit,
            ),
        )
        read = await _records(line, object, found, rep=rep)
        return [(object, person) for person in read if isinstance(person, CrmPerson)]


async def _records(
    line: Line, object: CrmObject, found: list[dict[str, Any]], *, rep: str
) -> list[CrmRecord]:
    """HubSpot's records of `object` as every CRM's are read, with the records each is
    associated with (and, for deals, the pipelines' stages) read beside them."""
    http, ids = line.http, [str(result.get("id")) for result in found]
    associated: Associated = {}
    for to in hubspot_records.ASSOCIATED[object.name] if ids else ():
        associated[to] = await _paced(
            line,
            "read",
            lambda token, to=to: hubspot.associations(http, token, object.name, to, ids),
        )
    stages: dict[str, PipelineStage] = {}
    if object.kind == "deal" and ids:
        stages = await _paced(line, "read", lambda token: hubspot.deal_stages(http, token))
    read = (
        hubspot_records.record(object, result, rep=rep, associated=associated, stages=stages)
        for result in found
    )
    return [record for record in read if record is not None]


class _HubSpotChanging:
    async def find_by_email(self, line: Line, email: str) -> list[tuple[str, str]]:
        found = await _paced(
            line, hubspot.SEARCH, lambda token: hubspot.contacts_by_email(line.http, token, email)
        )
        return [("contact", identifier) for identifier in found]

    async def create_person(
        self, line: Line, fields: Mapping[str, str], *, rep: str
    ) -> tuple[str, str]:
        body = crm_contacts.fields("hubspot", fields, rep)
        answer = await _paced(
            line, "write", lambda token: hubspot.create(line.http, token, "contacts", body)
        )
        return "contact", str(answer.get("id") or "")

    async def read(self, line: Line, word: str, crm_id: str, *, rep: str) -> CrmEditable:
        object, http = hubspot_changes.object_of(word), line.http
        asked = hubspot_changes.asked(object)
        found = await _paced(
            line,
            "read",
            lambda token: hubspot.batch_read(http, token, object.name, [crm_id], properties=asked),
        )
        if not found:
            raise ProviderError("not_found", f"HubSpot has no {word} {crm_id} any more.")
        stages: dict[str, PipelineStage] = {}
        if object.kind == "deal":
            stages = await _paced(line, "read", lambda token: hubspot.deal_stages(http, token))
        owner, owner_name = hubspot_changes.owner(found[0]), ""
        if owner and owner != rep:
            owner_name = await _paced(
                line, "read", lambda token: hubspot.owner_name(http, token, owner)
            )
        return hubspot_changes.editable(
            object, found[0], rep=rep, stages=stages, owner_name=owner_name
        )

    async def write(self, line: Line, record: CrmEditable, values: Mapping[CrmField, str]) -> None:
        name, http = hubspot_changes.object_of(record.word).name, line.http
        zone: tzinfo = UTC
        if "close_date" in values:
            zone = await _account_zone(line)
        properties = hubspot_changes.properties(record, dict(values), zone=zone)
        await _paced(
            line,
            "write",
            lambda token: hubspot.update(http, token, name, record.record.id, properties),
        )

    async def add_note(self, line: Line, record: CrmEditable, words: str, *, rep: str) -> str:
        body, http = hubspot_changes.note(record, words, rep=rep, now=line.now()), line.http
        made = await _paced(line, "write", lambda token: hubspot.create(http, token, "notes", body))
        return str(made.get("id") or "")


async def _account_zone(line: Line) -> tzinfo:
    """The account's time zone; UTC when Atlas's sign-in may not read the account's details."""
    http = line.http
    try:
        return await _paced(line, "read", lambda token: hubspot.time_zone(http, token))
    except ProviderError as error:
        if error.kind != "not_allowed":
            raise
        return UTC


async def _paced[T](line: Line, kind: str, request: Callable[[str], Awaitable[T]]) -> T:
    """`request` made with a fresh token, once a request of `kind` keeps within HubSpot's
    limits."""
    await line.keep_within(hubspot.LIMITS, kind)
    return await line.call(request)


CLIENTS = Clients(
    products={"crm": "HubSpot"}, crm_reading=_HubSpotReading(), crm_changing=_HubSpotChanging()
)
