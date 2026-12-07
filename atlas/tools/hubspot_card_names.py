"""Names for a contact card's links, from completed reads of its HubSpot connection."""

import sqlite3
from typing import Literal

from atlas.integrations.json_shapes import json_list, json_object, json_objects
from atlas.integrations.sales_catalogue import operations
from atlas.store.read_names import steps_read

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
    for tool, value in steps_read(database, task_id, newest_first=True, most=200):
        if tool != "RunAppAction":
            continue
        result = json_object(value)
        source = json_object(result.get("source"))
        if source.get("provider") != "hubspot" or source.get("connection_id") != connection:
            continue
        if (kind := _read_kind(source.get("action"))) is None:
            continue
        response = json_object(result.get("response"))
        records = json_objects(response["results"]) if "results" in response else [response]
        for record in records:
            identifier = _id(record.get("id"))
            if identifier is None:
                continue
            key = _key(connection, kind, identifier)
            if key not in wanted or key in names:
                continue
            name = json_object(record.get("properties")).get(_NAME_FIELD[kind])
            if isinstance(name, str) and (name := name.strip()) and name != identifier:
                names[key] = name
        if names.keys() == wanted:
            break
    return names


def _read_kind(action: object) -> RecordKind | None:
    if not isinstance(action, str) or (operation := operations("hubspot").get(action)) is None:
        return None
    parts = operation.path.strip("/").split("/")
    if not operation.reads or len(parts) < 4 or parts[:2] != ["crm", "objects"]:
        return None
    kind = _READ_KIND.get(parts[3])
    tail = parts[4:]
    if operation.method == "GET" and (not tail or len(tail) == 1 and tail[0].startswith("{")):
        return kind
    if operation.method == "POST" and tail in (["search"], ["batch", "read"]):
        return kind
    return None


def _key(connection: str, kind: RecordKind, identifier: str) -> str:
    return f"hubspot:{connection}:{kind}:{identifier}"


def _id(value: object) -> str | None:
    if isinstance(value, str) and value:
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return None
