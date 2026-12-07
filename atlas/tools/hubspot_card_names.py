"""Names for a contact card's links, from completed reads of its HubSpot connection."""

import sqlite3
from dataclasses import dataclass
from typing import Literal

from atlas.integrations.api_catalogue import BadCall
from atlas.integrations.json_shapes import json_list, json_object, json_objects
from atlas.integrations.sales_catalogue import Operation, operations
from atlas.store.read_names import CompletedStep, completed_steps

CREATE_CONTACT = (
    "crm_contacts__post-/crm/objects/2026-09/contacts_/crm/objects/2026-09-beta/{objectType}"
)

type RecordKind = Literal["company", "deal"]
_LINK_KIND: dict[int, RecordKind] = {1: "company", 279: "company", 4: "deal"}
_READ_KIND: dict[str, RecordKind] = {
    "companies": "company",
    "0-2": "company",
    "deals": "deal",
    "0-3": "deal",
}
_NAME_FIELD = {"company": "name", "deal": "dealname"}
_GET_BY_ID = "/crm/objects/2026-09/{objectType}/{objectId}"


@dataclass(frozen=True)
class _Read:
    kind: RecordKind
    requested_id: str | None = None


def contact_body(arguments: dict[str, object]) -> dict[str, object]:
    return json_object(arguments["body"]) if "body" in arguments else arguments


def association_key(connection: str, association: object) -> str | None:
    fields = json_object(association)
    identifier = _id(json_object(fields.get("to")).get("id"))
    kinds: set[RecordKind | None] = {
        _LINK_KIND.get(kind)
        for typed in json_objects(fields.get("types"))
        if typed.get("associationCategory") == "HUBSPOT_DEFINED"
        and isinstance(kind := typed.get("associationTypeId"), int)
        and not isinstance(kind, bool)
    }
    if identifier is None or len(kinds) != 1:
        return None
    kind = kinds.pop()
    return _key(connection, kind, identifier) if kind is not None else None


def names_for_links(
    database: sqlite3.Connection, task_id: str, connection: str, associations: object
) -> dict[str, str]:
    wanted = {
        key
        for association in json_list(associations)
        if (key := association_key(connection, association))
    }
    if not wanted:
        return {}
    names: dict[str, str] = {}
    for step in completed_steps(database, task_id, newest_first=True, most=200):
        if step.tool != "RunAppAction":
            continue
        result = json_object(step.answer)
        source = json_object(result.get("source"))
        if source.get("provider") != "hubspot" or source.get("connection_id") != connection:
            continue
        if (read := _record_read(source.get("action"), step)) is None:
            continue
        response = json_object(result.get("response"))
        records = (
            json_objects(response["results"])
            if read.requested_id is None and "results" in response
            else [response]
        )
        for record in records:
            identifier = _id(record.get("id"))
            if identifier is None or (
                read.requested_id is not None and identifier != read.requested_id
            ):
                continue
            key = _key(connection, read.kind, identifier)
            if key not in wanted or key in names:
                continue
            name = json_object(record.get("properties")).get(_NAME_FIELD[read.kind])
            if isinstance(name, str) and (name := name.strip()) and name != identifier:
                names[key] = name
        if names.keys() == wanted:
            break
    return names


def _record_read(action: object, step: CompletedStep) -> _Read | None:
    if not isinstance(action, str) or (operation := operations("hubspot").get(action)) is None:
        return None
    if operation.reads and operation.method == "GET" and operation.path == _GET_BY_ID:
        return _generic_get(operation, step.arguments)
    parts = operation.path.strip("/").split("/")
    if not operation.reads or len(parts) < 4 or parts[:2] != ["crm", "objects"]:
        return None
    kind = _READ_KIND.get(parts[3])
    if kind is None:
        return None
    tail = parts[4:]
    if operation.method == "GET" and (not tail or len(tail) == 1 and tail[0].startswith("{")):
        return _Read(kind)
    if operation.method == "POST" and tail in (["search"], ["batch", "read"]):
        return _Read(kind)
    return None


def _generic_get(operation: Operation, recorded: object) -> _Read | None:
    call = json_object(recorded)
    app = call.get("app")
    if not isinstance(app, str) or app.strip().casefold() != "hubspot":
        return None
    if call.get("action") != operation.id:
        return None
    arguments = json_object(call.get("arguments"))
    parameters = json_object(arguments.get("parameters"))
    object_type = parameters.get("objectType")
    kind = _READ_KIND.get(object_type) if isinstance(object_type, str) else None
    identifier = parameters.get("objectId")
    if kind is None or not isinstance(identifier, str) or not identifier:
        return None
    try:
        operation.arguments(arguments)
    except BadCall:
        return None
    return _Read(kind, identifier)


def _key(connection: str, kind: RecordKind, identifier: str) -> str:
    return f"hubspot:{connection}:{kind}:{identifier}"


def _id(value: object) -> str | None:
    if isinstance(value, str) and value:
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return None
