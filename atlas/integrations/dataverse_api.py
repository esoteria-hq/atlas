"""Dataverse's bounded sales operations discover metadata and never expose a generic HTTP route."""

import hashlib
import json
import re
import time
from collections.abc import Mapping
from typing import Any, cast
from uuid import UUID
from weakref import WeakKeyDictionary

import httpx

from atlas.integrations import api_responses, dataverse_cursors, dataverse_metadata, dataverse_oauth
from atlas.integrations.dataverse_metadata import SalesTable
from atlas.integrations.errors import ProviderError, busy, retry_after, said_in

type Json = dict[str, Any]
_BASE = "/api/data/v9.2/"
_METADATA = "LogicalName,EntitySetName,PrimaryIdAttribute,IsOptimisticConcurrencyEnabled"
_ATTRIBUTES = (
    "LogicalName,AttributeType,IsValidForRead,IsValidForCreate,IsValidForUpdate,RequiredLevel"
)
_ETAG = re.compile(r'W/"[!#-~]{1,200}"')
_SCHEMA_TTL = 900.0
_SCHEMA_MAX = 64
_SCHEMA_CACHE: WeakKeyDictionary[
    httpx.AsyncClient, dict[tuple[str, str], tuple[float, SalesTable]]
] = WeakKeyDictionary()


async def send(
    http: httpx.AsyncClient,
    token: str,
    action: str,
    arguments: Json,
    settings: Mapping[str, str] | None = None,
) -> httpx.Response:
    """Send only supported business operations at the account's immutable checked environment."""
    try:
        _, kept = dataverse_oauth.setup(settings or {})
    except ValueError as error:
        raise ProviderError("needs_reconnect", str(error)) from error
    origin = kept["environment"]
    if action == "get_identity":
        return await _request(http, token, "GET", origin + _BASE + "WhoAmI")
    if action == "list_tables":
        filters = " or ".join(f"LogicalName eq '{name}'" for name in dataverse_metadata.FIELDS)
        return await _request(
            http,
            token,
            "GET",
            origin + _BASE + "EntityDefinitions",
            params={"$select": _METADATA, "$filter": filters},
        )
    logical = dataverse_metadata.logical_name(arguments.get("table"))
    definition_url = origin + _BASE + f"EntityDefinitions(LogicalName='{logical}')"
    if action == "get_table":
        return await _request(http, token, "GET", definition_url, params={"$select": _METADATA})
    table = await _table(http, token, origin, logical)
    if action == "get_columns":
        allowed = dataverse_metadata.FIELDS[logical] | {
            table.primary_id,
            "createdon",
            "modifiedon",
            "statecode",
            "statuscode",
            "versionnumber",
        }
        return httpx.Response(
            200, json={"value": [item for name, item in table.columns.items() if name in allowed]}
        )
    resource = origin + _BASE + table.entity_set
    if action == "query_records":
        return await _query(http, token, resource, table, arguments)
    if action == "get_record":
        select = _select(table, arguments["select"])
        return await _request(
            http, token, "GET", resource + f"({arguments['id']})", params={"$select": select}
        )
    if action in {"create_record", "update_record"}:
        return await _write(http, token, resource, table, action, arguments)
    raise ProviderError("not_allowed", "This Dataverse operation is not supported.")


async def _table(http: httpx.AsyncClient, token: str, origin: str, logical: str) -> SalesTable:
    now = time.monotonic()  # real clock: a cache's freshness
    bucket = _SCHEMA_CACHE.setdefault(http, {})
    key = (origin, logical)
    cached = bucket.get(key)
    if cached is not None and 0.0 <= now - cached[0] < _SCHEMA_TTL:
        return cached[1]
    definition_url = origin + _BASE + f"EntityDefinitions(LogicalName='{logical}')"
    definition = await _request(http, token, "GET", definition_url, params={"$select": _METADATA})
    attributes = await _request(
        http, token, "GET", definition_url + "/Attributes", params={"$select": _ATTRIBUTES}
    )
    metadata = _json(attributes)
    await _limits(http, token, definition_url, logical, metadata)
    table = dataverse_metadata.from_answers(logical, _json(definition), metadata)
    bucket.pop(key, None)
    bucket[key] = (now, table)
    while len(bucket) > _SCHEMA_MAX:
        del bucket[next(iter(bucket))]
    return table


def _select(table: SalesTable, values: list[str]) -> str:
    for name in values:
        table.column(name)
    return ",".join(values)


async def _limits(
    http: httpx.AsyncClient, token: str, definition_url: str, logical: str, attributes: Json
) -> None:
    rows = attributes.get("value", [])
    if not isinstance(rows, list):
        raise ProviderError("failed", "Dataverse returned no column definitions.")
    business: dict[str, Json] = {}
    for value in cast(list[object], rows):
        if isinstance(value, dict):
            row = cast(Json, value)
            name = row.get("LogicalName")
            if isinstance(name, str) and name in dataverse_metadata.FIELDS[logical]:
                business[name] = row
    for kind in {str(column.get("AttributeType")) for column in business.values()}:
        constraint = (
            "MaxLength"
            if kind in {"String", "Memo"}
            else "MinValue,MaxValue"
            if kind in {"Integer", "BigInt", "Double", "Decimal", "Money"}
            else ""
        )
        if not constraint:
            continue
        names = [name for name, column in business.items() if column.get("AttributeType") == kind]
        response = await _request(
            http,
            token,
            "GET",
            definition_url + f"/Attributes/Microsoft.Dynamics.CRM.{kind}AttributeMetadata",
            params={
                "$select": "LogicalName," + constraint,
                "$filter": " or ".join(f"LogicalName eq '{name}'" for name in names),
            },
        )
        found = _json(response).get("value")
        if not isinstance(found, list):
            raise ProviderError("failed", "Dataverse returned no typed column constraints.")
        for value in cast(list[object], found):
            if isinstance(value, dict):
                row = cast(Json, value)
                if row.get("LogicalName") in names:
                    business[row["LogicalName"]].update(row)


async def _query(
    http: httpx.AsyncClient, token: str, resource: str, table: SalesTable, arguments: Json
) -> httpx.Response:
    params: dict[str, str] | None = {"$select": _select(table, arguments["select"])}
    conditions: list[str] = []
    for entry in arguments.get("filters", []):
        column = table.column(entry["field"])
        value, operator = (
            dataverse_metadata.filter_literal(column, entry["value"]),
            entry["operator"],
        )
        if operator in {"contains", "startswith", "endswith"}:
            if column.get("AttributeType") not in {"String", "Memo"} or not isinstance(
                entry["value"], str
            ):
                raise ProviderError("failed", "String filters need a text column and text value.")
            conditions.append(f"{operator}({entry['field']},{value})")
        else:
            conditions.append(f"{entry['field']} {operator} {value}")
    if conditions:
        params["$filter"] = " and ".join(conditions)
    order = arguments.get("order", [])
    for row in order:
        table.column(row["field"])
    if order:
        params["$orderby"] = ",".join(
            row["field"] + (" desc" if row.get("descending") else " asc") for row in order
        )
    page_size = arguments.get("page_size", 25)
    fingerprint = hashlib.sha256(
        json.dumps(
            {"resource": resource, "params": params, "page_size": page_size}, sort_keys=True
        ).encode()
    ).hexdigest()
    url = resource
    if cursor := arguments.get("cursor"):
        url = dataverse_cursors.resolve(cursor, resource, fingerprint)
        params = None
    response = await _request(
        http, token, "GET", url, params=params, extra={"Prefer": f"odata.maxpagesize={page_size}"}
    )
    answer = _json(response)
    following = answer.pop("@odata.nextLink", None)
    if following:
        answer["cursor"] = dataverse_cursors.keep(following, resource, fingerprint)
    answer["has_more"] = bool(following)
    return httpx.Response(200, json=answer)


async def _write(
    http: httpx.AsyncClient,
    token: str,
    resource: str,
    table: SalesTable,
    action: str,
    arguments: Json,
) -> httpx.Response:
    update = action == "update_record"
    values = table.fields(arguments["fields"], operation="update" if update else "create")
    headers = {"Prefer": "return=representation"}
    if update:
        etag = arguments["etag"]
        if not table.concurrency or not isinstance(etag, str) or _ETAG.fullmatch(etag) is None:
            raise ProviderError(
                "not_allowed",
                "This update needs a concurrency-enabled table and the record's exact ETag.",
            )
        resource += f"({UUID(arguments['id'])})"
        headers["If-Match"] = etag
    try:
        response = await _request(
            http, token, "PATCH" if update else "POST", resource, body=values, extra=headers
        )
    except httpx.HTTPError as error:
        raise ProviderError(
            "failed",
            "The Dataverse write outcome is unknown. Read the record before retrying.",
            uncertain=True,
        ) from error
    return await _verify(
        http, token, resource, table, response, arguments.get("id") if update else None, values
    )


async def _verify(
    http: httpx.AsyncClient,
    token: str,
    resource: str,
    table: SalesTable,
    response: httpx.Response,
    record_id: object,
    values: Json,
) -> httpx.Response:
    try:
        if record_id is None:
            if response.content:
                record_id = _json(response).get(table.primary_id)
            else:
                location = response.headers.get("OData-EntityId", "")
                match = re.fullmatch(re.escape(resource) + r"\(([0-9a-fA-F-]{36})\)", location)
                record_id = match[1] if match else None
        identifier = str(UUID(str(record_id)))
        url = resource if resource.endswith(f"({identifier})") else resource + f"({identifier})"
        verified = await _request(
            http, token, "GET", url, params={"$select": ",".join([table.primary_id, *values])}
        )
        actual = _json(verified)
        if str(UUID(str(actual.get(table.primary_id)))) != identifier:
            raise ValueError("The returned record identity changed.")
        matches = all(actual.get(name) == value for name, value in values.items())
        return httpx.Response(
            200,
            json={
                "accepted": True,
                "record": actual,
                "verification": {"matches": matches, "fields": list(values)},
            },
        )
    except (ProviderError, httpx.HTTPError, ValueError) as error:
        raise ProviderError(
            "failed",
            "Dataverse accepted the change but Atlas could not verify the resulting record."
            " Do not repeat the write; read it first.",
            uncertain=True,
        ) from error


async def _request(
    http: httpx.AsyncClient,
    token: str,
    method: str,
    url: str,
    *,
    params: Mapping[str, str] | None = None,
    body: Json | None = None,
    extra: Mapping[str, str] | None = None,
) -> httpx.Response:
    headers = {
        "Authorization": "Bearer " + token,
        "Accept": "application/json",
        "OData-MaxVersion": "4.0",
        "OData-Version": "4.0",
        **(extra or {}),
    }
    if body is not None:
        headers["Content-Type"] = "application/json"
    response = await api_responses.bounded_request(
        http,
        method,
        url,
        params=httpx.QueryParams(params) if params is not None else None,
        content=json.dumps(body).encode() if body is not None else None,
        headers=headers,
        maximum=2_000_000,
    )
    if response.is_error:
        status = response.status_code
        kind = (
            "token_refused"
            if status == 401
            else "rate_limited"
            if busy(response)
            else "not_allowed"
            if status == 403
            else "not_found"
            if status == 404
            else "failed"
        )
        message = "Dataverse said: " + said_in(response)
        if status == 412:
            message = "The Dataverse record changed. Read it again and reconcile before updating."
        raise ProviderError(
            kind,
            message,
            status=status,
            retry_after=retry_after(response) if busy(response) else None,
        )
    if response.content:
        try:
            _json(response)
        except ProviderError as error:
            if method not in {"GET", "HEAD"}:
                raise ProviderError("failed", str(error), uncertain=True) from error
            raise
    return response


def _json(response: httpx.Response) -> Json:
    try:
        result: object = response.json()
    except ValueError as error:
        raise ProviderError("failed", "Dataverse sent an invalid response.") from error
    if not isinstance(result, dict):
        raise ProviderError("failed", "Dataverse sent an invalid response.")
    data = cast(Json, result)
    if "error" in data:
        raise ProviderError("failed", "Dataverse reported an error; the result is not complete.")
    return data
