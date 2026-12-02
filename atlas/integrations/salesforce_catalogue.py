"""Catalogued Salesforce CRM routes; org describes supply custom object and field definitions."""

import re

from atlas.integrations.sales_catalogue import Json, Operation
from atlas.integrations.salesforce import API_VERSION

_ROUTES = (
    ("resources", "GET", "", "List this org's available API resources"),
    ("describe_objects", "GET", "/sobjects", "List standard and custom CRM objects"),
    (
        "describe_object",
        "GET",
        "/sobjects/{object}/describe",
        "Describe object fields and permissions",
    ),
    ("query", "GET", "/query", "Query CRM records using SOQL"),
    ("query_all", "GET", "/queryAll", "SOQL including archived and deleted records"),
    ("query_more", "GET", "/query/{cursor}", "Continue SOQL using nextRecordsUrl's locator"),
    ("search", "GET", "/search", "Search CRM records using SOSL"),
    ("record_get", "GET", "/sobjects/{object}/{id}", "Read a standard or custom CRM record"),
    ("record_create", "POST", "/sobjects/{object}", "Create a standard or custom CRM record"),
    ("record_update", "PATCH", "/sobjects/{object}/{id}", "Update a standard or custom CRM record"),
    (
        "record_delete",
        "DELETE",
        "/sobjects/{object}/{id}",
        "Delete one CRM record after exact review",
    ),
    ("record_upsert", "PATCH", "/sobjects/{object}/{field}/{value}", "Upsert using an external ID"),
    ("composite", "POST", "/composite", "Execute composite CRM requests after exact review"),
    ("composite_graph", "POST", "/composite/graph", "Execute graphs of dependent CRM requests"),
    ("collections_get", "GET", "/composite/sobjects/{object}", "Read a collection of records"),
    ("collections_create", "POST", "/composite/sobjects", "Create records in a collection"),
    ("collections_update", "PATCH", "/composite/sobjects", "Update records in a collection"),
    (
        "collections_delete",
        "DELETE",
        "/composite/sobjects",
        "Delete a collection after exact review",
    ),
    ("tree_create", "POST", "/composite/tree/{object}", "Create a tree of related CRM records"),
    ("limits", "GET", "/limits", "Read this org's API limits"),
    ("actions_list", "GET", "/actions/{kind}", "Discover invocable standard or custom actions"),
    (
        "custom_actions_list",
        "GET",
        "/actions/custom/{type}",
        "Discover custom flow or Apex actions",
    ),
    (
        "custom_action_run",
        "POST",
        "/actions/custom/{type}/{action}",
        "Run a discovered flow or Apex action",
    ),
    (
        "action_run",
        "POST",
        "/actions/{kind}/{action}",
        "Run a flow or invocable action; may send emails",
    ),
    ("bulk_query_create", "POST", "/jobs/query", "Create a Bulk API query job"),
    ("bulk_query_get", "GET", "/jobs/query/{id}", "Read Bulk query status"),
    ("bulk_query_results", "GET", "/jobs/query/{id}/results", "Fetch Bulk query results"),
    ("bulk_ingest_create", "POST", "/jobs/ingest", "Create a Bulk ingest job"),
    ("bulk_ingest_get", "GET", "/jobs/ingest/{id}", "Read Bulk ingest status"),
    (
        "bulk_ingest_upload",
        "PUT",
        "/jobs/ingest/{id}/batches",
        "Upload CSV records for Bulk ingest",
    ),
    ("bulk_ingest_update", "PATCH", "/jobs/ingest/{id}", "Close or abort a Bulk ingest job"),
    ("tooling_query", "GET", "/tooling/query", "Query metadata using the Tooling API"),
    ("tooling_query_more", "GET", "/tooling/query/{cursor}", "Continue a Tooling SOQL query"),
    ("reports_list", "GET", "/analytics/reports", "List analytics reports"),
    ("report_get", "GET", "/analytics/reports/{id}", "Run and read a CRM analytics report"),
    ("report_describe", "GET", "/analytics/reports/{id}/describe", "Describe a report"),
)

_ARRAY: Json = {"type": "array", "items": {"type": "string"}, "minItems": 1}
_QUERY: dict[str, dict[str, Json]] = {
    name: {"q": {"type": "string", "minLength": 1, "required": True}}
    for name in ("query", "query_all", "search", "tooling_query")
} | {
    "record_get": {"fields": _ARRAY},
    "collections_get": {
        "ids": {**_ARRAY, "required": True},
        "fields": {**_ARRAY, "required": True},
    },
    "collections_delete": {"ids": {**_ARRAY, "required": True}, "allOrNone": {"type": "boolean"}},
    "bulk_query_results": {
        "locator": {"type": "string"},
        "maxRecords": {"type": "integer", "minimum": 1},
    },
}


def operations() -> dict[str, Operation]:
    """Fixed URI templates only; no model-supplied host, arbitrary path or HTTP verb."""
    found: dict[str, Operation] = {}
    for name, verb, path, about in _ROUTES:
        names = re.findall(r"\{([^}]+)\}", path)
        parameters = tuple(
            {
                "name": n,
                "in": "path",
                "required": True,
                "schema": {"type": "string", "minLength": 1},
            }
            for n in names
        )
        properties: Json = {n: {"type": "string", "minLength": 1} for n in names}
        for field, described in _QUERY.get(name, {}).items():
            field_schema = {k: v for k, v in described.items() if k != "required"}
            parameters += (
                {
                    "name": field,
                    "in": "query",
                    "required": described.get("required", False),
                    "schema": field_schema,
                    "style": "form",
                    "explode": False,
                },
            )
            properties[field] = field_schema
            if described.get("required"):
                names.append(field)
        schema: Json = {
            "type": "object",
            "properties": {
                "parameters": {
                    "type": "object",
                    "properties": properties,
                    "required": names,
                    "additionalProperties": False,
                }
            },
            "additionalProperties": False,
        }
        if names:
            schema["required"] = ["parameters"]
        if verb in {"POST", "PATCH", "PUT"}:
            schema["properties"]["body"] = {"type": "string" if verb == "PUT" else "object"}
            schema.setdefault("required", []).append("body")
        found[name] = Operation(
            name,
            verb,
            "/services/data/" + API_VERSION + path,
            about,
            parameters,
            schema,
            verb == "GET",
            "text/csv" if verb == "PUT" else "application/json",
        )
    return found
