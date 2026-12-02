"""Builds atlas/integrations/catalogues/copper.json from Copper's published descriptions of its
Developer API v1: its OpenAPI description, which covers 27 of its paths and reads only, and the
Postman collection its developer site offers, which has the rest (fetching a record, creating,
changing, converting, relating and deleting one). Each method the apps' shared pair offers
(`atlas.integrations.api_apps`) is taken from the OpenAPI description where it has it, else from
the collection, its body's fields from the record's schema in the OpenAPI description where there
is one (less what Copper sets itself, and `custom_fields`, which a change must never echo back:
old Atlas found it wipes the record's links), else from the collection's example.

Left out: files (an upload goes to another host), webhooks (they send Copper's records to any
address) and the collection's second examples of a search or an upsert.

Run by hand when Copper's API changes (`uv run python scripts/build_copper_catalogue.py`), and
commit the result: Atlas never fetches it at runtime.
"""

import json
import re
from typing import cast

from catalogue_steps import (
    CATALOGUES,
    Json,
    about_text,
    check_unique_ids,
    fetched_json,
    field,
    parameter,
    schema_type,
    short,
    write_catalogue,
)

OPENAPI = "https://developer.copper.com/v1/openapi.json"
COLLECTION = "https://developer.copper.com/download/copper_postman_collection.json"
OUT = CATALOGUES / "copper.json"

# The collection's requests the OpenAPI description lacks, by their name there: the id Atlas gives
# each, and its path under the API's base, checked against the collection's.
FROM_COLLECTION: dict[str, tuple[str, str]] = {
    "Fetch Account Details": ("getAccount", "/account"),
    "Fetch a Lead by ID": ("getLead", "/leads/{id}"),
    "Create a New Lead": ("createLead", "/leads"),
    "Update a Lead": ("updateLead", "/leads/{id}"),
    "Delete a Lead": ("deleteLead", "/leads/{id}"),
    "UPSERT a Lead": ("upsertLead", "/leads/upsert"),
    "CONVERT a Lead": ("convertLead", "/leads/{id}/convert"),
    "Fetch a Person by ID": ("getPerson", "/people/{id}"),
    "Create a New Person": ("createPerson", "/people"),
    "Update a Person": ("updatePerson", "/people/{id}"),
    "Delete a Person": ("deletePerson", "/people/{id}"),
    "Fetch a Company by ID": ("getCompany", "/companies/{id}"),
    "Create a New Company ": ("createCompany", "/companies"),
    "Update a Company": ("updateCompany", "/companies/{id}"),
    "Delete a Company": ("deleteCompany", "/companies/{id}"),
    "Create a New Opportunity": ("createOpportunity", "/opportunities"),
    "Update an Opportunity": ("updateOpportunity", "/opportunities/{id}"),
    "Delete an Opportunity": ("deleteOpportunity", "/opportunities/{id}"),
    "List Stages in a Pipeline": ("listPipelineStagesInPipeline", "/pipeline_stages/pipeline/{id}"),
    "Fetch a Project by ID": ("getProject", "/projects/{id}"),
    "Create a New Project": ("createProject", "/projects"),
    "Update a Project": ("updateProject", "/projects/{id}"),
    "Delete a Project": ("deleteProject", "/projects/{id}"),
    "List Projects (Search)": ("searchProjects", "/projects/search"),
    "Fetch a Task by ID": ("getTask", "/tasks/{id}"),
    "Create a New Task": ("createTask", "/tasks"),
    "Update a Task": ("updateTask", "/tasks/{id}"),
    "Delete a Task": ("deleteTask", "/tasks/{id}"),
    "Fetch an Activity by ID": ("getActivity", "/activities/{id}"),
    "Create a New Activity": ("createActivity", "/activities"),
    "Delete an Activity": ("deleteActivity", "/activities/{id}"),
    "Fetch a Custom Field Definition": (
        "getCustomFieldDefinition",
        "/custom_field_definitions/{id}",
    ),
    "Create a new custom field definition": (
        "createCustomFieldDefinition",
        "/custom_field_definitions",
    ),
    "Update an existing custom field definition": (
        "updateCustomFieldDefinition",
        "/custom_field_definitions/{id}",
    ),
    "Delete a Custom Field Definition": (
        "deleteCustomFieldDefinition",
        "/custom_field_definitions/{id}",
    ),
    "Get Custom Activity Type": ("getCustomActivityType", "/custom_activity_types/{id}"),
    "Create a New Custom Activity Type": ("createCustomActivityType", "/custom_activity_types"),
    "Update an Existing Custom Activity Type": (
        "updateCustomActivityType",
        "/custom_activity_types/{id}",
    ),
    "List the connections on specified entity": ("listRelatedLinks", "/related_links"),
    "Create a connection": ("createRelatedLink", "/related_links"),
    "Delete a connection": ("deleteRelatedLink", "/related_links/{id}"),
    "Relate an existing record to an Entity": ("relateRecord", "/{entity}/{entity_id}/related"),
    "Remove relationship between record and Entity": (
        "unrelateRecord",
        "/{entity}/{entity_id}/related",
    ),
    "List attached files of an entity record": ("listFiles", "/{entity}/{entity_id}/files"),
    "Get metadata of a specific attached file": (
        "getFile",
        "/{entity}/{entity_id}/files/{file_id}",
    ),
}
# The record a method creates or changes, whose schema in the OpenAPI description gives its body.
RECORDS: dict[str, str] = {
    "createLead": "Lead",
    "updateLead": "Lead",
    "createPerson": "Person",
    "updatePerson": "Person",
    "createCompany": "Company",
    "updateCompany": "Company",
    "createOpportunity": "Opportunity",
    "updateOpportunity": "Opportunity",
    "createTask": "Task",
    "updateTask": "Task",
    "createActivity": "Activity",
}
# The fields of a record Copper sets itself, and `custom_fields`, never sent back.
NOT_SENT = frozenset(
    {
        *("id", "date_created", "date_modified", "date_last_contacted", "interaction_count"),
        *("leads_converted_from", "date_lead_created", "user_id", "old_value", "new_value"),
        *("pipeline_is_revenue", "pipeline_type", "custom_fields"),
    }
)
# What a path parameter is, where the collection names none.
PATH_PARAMETERS: dict[str, str] = {
    "id": "The record's id.",
    "entity": "The kind of record, plural: leads, people, companies, opportunities, projects,"
    " tasks.",
    "entity_id": "The record's id.",
    "file_id": "The file's id.",
}
# Words a rep would use for what a method does, which Copper's don't say.
HINTS: dict[str, str] = {
    "searchOpportunities": "deals pipeline stage close date won lost",
    "getOpportunity": "deal",
    "createOpportunity": "deal new",
    "updateOpportunity": "deal move stage close won lost amount value",
    "searchPeople": "contacts people find someone",
    "createActivity": "log a note call meeting",
    "searchActivities": "notes calls meetings logged",
    "listPipelines": "deal stages",
}
_ABOUT, _FIELD = 300, 100
_METHODS = ("get", "post", "put", "patch", "delete")


def main() -> None:
    openapi, collection = fetched_json(OPENAPI), fetched_json(COLLECTION)
    schemas: Json = openapi.get("components", {}).get("schemas", {})
    operations = [
        _from_openapi(path, method, operation)
        for path, item in openapi["paths"].items()
        for method, operation in item.items()
        if method in _METHODS
    ]
    named = {request["name"]: request for request in _requests(collection["item"])}
    missing = sorted(set(FROM_COLLECTION) - set(named))
    if missing:
        raise SystemExit(f"Copper's collection no longer has: {missing}")
    for name, (method_id, path) in FROM_COLLECTION.items():
        operations.append(_from_collection(named[name], method_id, path, schemas))
    check_unique_ids(operations)
    operations.sort(key=lambda entry: entry["id"])
    write_catalogue(OUT, {"source": [OPENAPI, COLLECTION], "operations": operations})
    reading = sum(entry["reads"] for entry in operations)
    print(f"wrote {len(operations)} Copper methods ({reading} read) to {OUT}")


def _from_openapi(path: str, method: str, operation: Json) -> Json:
    """A method of the OpenAPI description: every one of them only reads, its searches among
    them (POSTs with a body)."""
    parameters: Json = {}
    for given in operation.get("parameters", []):
        if given.get("in") not in ("path", "query"):
            continue
        parameters[given["name"]] = parameter(
            given["in"],
            schema_type(given.get("schema", {})),
            short(given.get("description", ""), _FIELD),
            required=bool(given.get("required")),
        )
    content = operation.get("requestBody", {}).get("content", {}).get("application/json", {})
    body = {
        name: _field(schema_type(described), described.get("description", ""))
        for name, described in content.get("schema", {}).get("properties", {}).items()
    }
    summary, description = operation.get("summary", ""), operation.get("description", "")
    return _entry(
        operation["operationId"], method.upper(), path, operation, parameters, body, reads=True
    ) | {"about": _about(summary, description)}


def _from_collection(request: Json, method_id: str, path: str, schemas: Json) -> Json:
    """A method of the collection, its path checked against the collection's: path parameters
    named as `path` names them, query parameters and body fields as the collection's request
    has them (a record's body from its schema, where it has one)."""
    asked = cast(Json, request["request"])
    url = asked["url"]
    given = re.sub(r"\{\{base_url\}\}", "", str(url["raw"]).split("?")[0]).rstrip("/")
    if _shape(given) != _shape(path):
        raise SystemExit(f"Copper's {request['name']} is at {given}, not {path}")
    parameters: Json = {
        name: parameter("path", "string", PATH_PARAMETERS[name], required=True)
        for name in re.findall(r"\{([a-z_]+)\}", path)
    }
    for query in cast(list[Json], url.get("query") or []):
        parameters[query["key"]] = parameter("query", "string", "")
    method = str(asked["method"])
    record = RECORDS.get(method_id)
    if record is not None:
        fields: Json = schemas[record].get("properties", {})
        body = {
            name: _field(schema_type(described), described.get("description", ""))
            for name, described in fields.items()
            if name not in NOT_SENT
        }
    else:
        body = _example_body(asked)
    # A search is a POST that only reads, as the OpenAPI description's searches are.
    reads = method == "GET" or path.endswith("/search")
    entry = _entry(method_id, method, path, request, parameters, body, reads=reads)
    return entry | {"about": _about(str(request["name"]).strip(), asked.get("description", ""))}


def _entry(
    method_id: str,
    method: str,
    path: str,
    source: Json,
    parameters: Json,
    body: Json,
    *,
    reads: bool,
) -> Json:
    tags = source.get("tags") or [path.strip("/").split("/")[0]]
    entry: Json = {
        "id": method_id,
        "method": method,
        "path": path,
        "family": str(tags[0]),
        "parameters": parameters,
        "reads": reads,
    }
    if body and method != "GET":
        entry["body"] = body
    if method_id in HINTS:
        entry["hints"] = HINTS[method_id]
    return entry


def _example_body(asked: Json) -> Json:
    """The fields of the collection's example body, each typed by its example value."""
    raw = str(cast(Json, asked.get("body") or {}).get("raw", "")).strip()
    if not raw:
        return {}
    example = cast(Json, json.loads(raw))
    kinds = {bool: "boolean", int: "integer", float: "number", str: "string", list: "array"}
    return {
        name: kinds.get(type(value), "object")  # pyright: ignore[reportUnknownArgumentType] - the catalogue's JSON is untyped
        for name, value in example.items()
        if name not in NOT_SENT
    }


def _requests(items: list[Json]) -> list[Json]:
    found: list[Json] = []
    for item in items:
        found += _requests(item["item"]) if "item" in item else [item]
    return found


def _shape(path: str) -> str:
    """The path with each parameter's name left out: /leads/{id} is /leads/{{example_lead_id}}."""
    return re.sub(r"\{\{?[^}]+\}\}?", "{}", path)


def _field(kind: str, about: str) -> str:
    return field(kind, short(about, _FIELD))


def _about(summary: str, description: str) -> str:
    """The summary, then the description's first paragraph that isn't a table or a heading."""
    return about_text(summary, description, skip=("|", "#", "*"), limit=_ABOUT)


if __name__ == "__main__":
    main()
