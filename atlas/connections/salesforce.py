"""Salesforce's clients: reading the rep's Salesforce into the Rolodex (`crm_reading`, its
contacts and leads searched by words for a live lookup too), changing an opportunity, contact or
lead the rep approved a change to (`crm_changing`), and none of the kinds email, calendars, files,
people and Slack go through. Every request goes to the CRM account's address and keeps within the
pace Atlas keeps there (`salesforce.LIMITS`) before it goes (`_paced`)."""

import json
import logging
from collections.abc import Awaitable, Callable, Mapping
from typing import Any, cast

from atlas.connections.clients import Clients, Line, crm_address
from atlas.integrations import (
    crm_contacts,
    crm_lists,
    salesforce,
    salesforce_changes,
    salesforce_records,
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
from atlas.integrations.salesforce import QueryPage, SalesforceError

logger = logging.getLogger(__name__)


class _SalesforceReading:
    @property
    def objects(self) -> tuple[CrmObject, ...]:
        return salesforce_records.OBJECTS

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
        if salesforce_records.on_records(object):
            return await _on_records(line, object, rep, since, until, newest_first, cursor, on)
        found = await _page(line, object, rep, since, until, newest_first, cursor)
        records = await _records(line, object, found.records, rep=rep)
        next = (
            None
            if found.next is None
            else json.dumps(
                {
                    "next": found.next,
                    "after": salesforce_records.after_record(object, found.records[-1]),
                }
            )
        )
        return CrmPage(records, next)

    async def records(
        self, line: Line, kind: CrmKind, ids: list[str], *, rep: str
    ) -> list[CrmRecord]:
        read = list[CrmRecord]()
        for object, soql in salesforce_records.by_id(kind, ids):
            found = await _every_batch(line, soql, every=False)
            read += await _records(line, object, found, rep=rep)
        return read

    async def search(
        self, line: Line, words: str, *, rep: str, limit: int
    ) -> list[tuple[CrmObject, CrmPerson]]:
        address = crm_address(line, "Salesforce")
        sosl = salesforce_records.search(salesforce.sosl_words(words), limit)
        found = await _paced(line, lambda token: salesforce.search(line.http, token, address, sosl))
        people: list[tuple[CrmObject, CrmPerson]] = []
        for record in found:
            object = salesforce_records.object_of(record)
            read = salesforce_records.record(object, record, rep=rep, linked={})
            if isinstance(read, CrmPerson):
                people.append((object, read))
        return people


async def _page(
    line: Line,
    object: CrmObject,
    rep: str,
    since: float,
    until: float | None,
    newest_first: bool,
    cursor: str | None,
) -> QueryPage:
    after = None
    if cursor is not None:
        saved = cast(dict[str, str], json.loads(cursor)) if cursor.startswith("{") else None
        next = saved["next"] if saved else cursor
        try:
            return await _more(line, next)
        except SalesforceError as error:
            if error.code != "INVALID_QUERY_LOCATOR":
                raise
            after = saved["after"] if saved else None
    soql = salesforce_records.soql(
        object,
        rep=rep,
        since=since,
        until=until,
        newest_first=newest_first,
        after=after,
    )
    return await _query(line, soql, every=salesforce_records.every(object))


async def _on_records(
    line: Line,
    object: CrmObject,
    rep: str,
    since: float,
    until: float | None,
    newest_first: bool,
    cursor: str | None,
    on: ReadIn,
) -> CrmPage:
    """A page of an object read only on the records read in: their ids are named a few hundred
    at a time, each list's pages asked in turn (`crm_lists`)."""
    lists = salesforce_records.lists_on(on)

    async def listed(at: int, after: str | None) -> tuple[list[CrmRecord], str | None]:
        soql = salesforce_records.soql(
            object,
            rep=rep,
            since=since,
            until=until,
            newest_first=newest_first,
            on=lists[at],
            after=after,
        )
        found = await _every_batch(line, soql, every=salesforce_records.every(object))
        records = await _records(line, object, found, rep=rep)
        return records, salesforce_records.next_after(object, found)

    top = until if until is not None else line.now()
    return await crm_lists.in_turn(len(lists), cursor, listed, top=top)


class _SalesforceChanging:
    async def find_by_email(self, line: Line, email: str) -> list[tuple[str, str]]:
        address = crm_address(line, "Salesforce")
        found: list[tuple[str, str]] = []
        for object, word in (("Contact", "contact"), ("Lead", "lead")):
            where = " AND IsConverted=false" if object == "Lead" else ""
            query = (
                "SELECT Id FROM "
                + object
                + " WHERE Email="
                + salesforce.soql_text(email)
                + where
                + " LIMIT 3"
            )
            page = await _paced(
                line, lambda token, query=query: salesforce.query(line.http, token, address, query)
            )
            found.extend((word, str(row["Id"])) for row in page.records)
        return found

    async def create_person(
        self, line: Line, fields: Mapping[str, str], *, rep: str
    ) -> tuple[str, str]:
        body = crm_contacts.fields("salesforce", fields, rep)
        address = crm_address(line, "Salesforce")
        identifier = await _paced(
            line, lambda token: salesforce.create(line.http, token, address, "Contact", body)
        )
        return "contact", identifier

    async def read(self, line: Line, word: str, crm_id: str, *, rep: str) -> CrmEditable:
        object = salesforce_changes.object_of(word)
        found = await _query(line, salesforce_changes.soql(object, crm_id), every=False)
        if not found.records:
            raise ProviderError("not_found", f"Salesforce has no {word} {crm_id} any more.")
        stages: dict[str, str] = {}
        if object.kind == "deal":
            listed = await _query(line, salesforce_changes.STAGES, every=False)
            stages = salesforce_changes.stages(listed.records)
        return salesforce_changes.editable(object, found.records[0], rep=rep, stages=stages)

    async def write(self, line: Line, record: CrmEditable, values: Mapping[CrmField, str]) -> None:
        address = crm_address(line, "Salesforce")
        name = salesforce_changes.object_of(record.word).name
        fields = salesforce_changes.fields(record, dict(values))
        await _paced(
            line,
            lambda token: salesforce.update(
                line.http, token, address, name, record.record.id, fields
            ),
        )

    async def add_note(self, line: Line, record: CrmEditable, words: str, *, rep: str) -> str:
        address = crm_address(line, "Salesforce")
        fields = salesforce_changes.note(record, words)
        return await _paced(
            line, lambda token: salesforce.create(line.http, token, address, "Note", fields)
        )


async def _records(
    line: Line, object: CrmObject, found: list[dict[str, Any]], *, rep: str
) -> list[CrmRecord]:
    """Salesforce's records of `object` as every CRM's are read, with what each Lightning note is
    linked to, and its whole words, read beside them."""
    linked: dict[str, tuple[str, ...]] = {}
    if object.name in salesforce_records.LINKED:
        ids = [str(record.get("Id")) for record in found]
        for start in range(0, len(ids), salesforce_records.IDS_AT_ONCE):
            soql = salesforce_records.links(ids[start : start + salesforce_records.IDS_AT_ONCE])
            for link in await _every_batch(line, soql, every=False):
                document = str(link.get("ContentDocumentId"))
                linked[document] = (*linked.get(document, ()), str(link.get("LinkedEntityId")))
        found = [await _in_full(line, record) for record in found]
    read = (salesforce_records.record(object, record, rep=rep, linked=linked) for record in found)
    return [record for record in read if record is not None]


async def _in_full(line: Line, found: dict[str, Any]) -> dict[str, Any]:
    """A Lightning note with its whole words, its latest version's body; with only its preview
    when Salesforce won't give the body, which the log says."""
    address, version = crm_address(line, "Salesforce"), salesforce_records.version(found)
    try:
        body = await _paced(
            line, lambda token: salesforce.version_data(line.http, token, address, version)
        )
    except (SalesforceError, ValueError) as error:
        if isinstance(error, SalesforceError) and error.code == "REQUEST_LIMIT_EXCEEDED":
            raise
        logger.warning(
            "Salesforce note %s: its whole words couldn't be read (%s), so the AI reads only its"
            " preview.",
            found.get("Id"),
            error,
        )
        return found
    return salesforce_records.in_full(found, body)


async def _query(line: Line, soql: str, *, every: bool) -> QueryPage:
    address = crm_address(line, "Salesforce")
    return await _paced(
        line, lambda token: salesforce.query(line.http, token, address, soql, every=every)
    )


async def _every_batch(line: Line, soql: str, *, every: bool) -> list[dict[str, Any]]:
    """Every record `soql` finds, batch after batch: Salesforce may answer fewer than a query's
    LIMIT a batch, with where the next is (`headers_queryoptions`: "no guarantee that the
    requested batch size is the actual batch size")."""
    found = await _query(line, soql, every=every)
    records = list(found.records)
    while found.next is not None:
        found = await _more(line, found.next)
        records += found.records
    return records


async def _more(line: Line, next: str) -> QueryPage:
    address = crm_address(line, "Salesforce")
    return await _paced(line, lambda token: salesforce.more(line.http, token, address, next))


async def _paced[T](line: Line, request: Callable[[str], Awaitable[T]]) -> T:
    """`request` made with a fresh token, once it keeps within the pace Atlas keeps in
    Salesforce."""
    await line.keep_within(salesforce.LIMITS, salesforce.REQUEST)
    return await line.call(request)


CLIENTS = Clients(
    products={"crm": "Salesforce"},
    crm_reading=_SalesforceReading(),
    crm_changing=_SalesforceChanging(),
)
