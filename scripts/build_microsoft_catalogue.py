"""Builds atlas/integrations/catalogues/microsoft.json from Microsoft's published OpenAPI
description of Graph v1.0: the operations on the rep's own mail, calendar, files (SharePoint's too),
contacts, To Do, OneNote and Teams, as `SearchMicrosoftMethods` and `RunMicrosoftMethod` read them.

Run by hand when Graph changes (`uv run python scripts/build_microsoft_catalogue.py`), and commit
the result: Atlas never fetches it at runtime. The source is about 45 MB of YAML, so this takes a
minute or two.
"""

import re
import tempfile
from typing import cast
from urllib.request import urlretrieve

import yaml
from catalogue_steps import CATALOGUES, Json, field, short, write_catalogue

SOURCE = "https://raw.githubusercontent.com/microsoftgraph/msgraph-metadata/master/openapi/v1.0/openapi.yaml"
OUT = CATALOGUES / "microsoft.json"

# Each product the rep ticks on Microsoft's consent page, and the paths it covers.
PRODUCTS: list[tuple[str, tuple[str, ...]]] = [
    ("Outlook", ("/me/messages", "/me/mailFolders", "/me/outlook", "/me/sendMail")),
    (
        "Calendar",
        ("/me/events", "/me/calendar", "/me/calendars", "/me/calendarView", "/me/findMeetingTimes"),
    ),
    ("OneDrive", ("/me/drive", "/drives", "/sites")),
    ("Contacts", ("/me/contacts", "/me/contactFolders", "/me/people")),
    ("To Do", ("/me/todo",)),
    ("OneNote", ("/me/onenote",)),
    ("Teams", ("/me/chats", "/me/joinedTeams", "/me/onlineMeetings", "/chats", "/teams")),
]
# Atlas may only read these (SharePoint is asked for with Sites.Read.All), and only a site's
# files, lists, pages and subsites: the rest is how a site is administered.
_READ_ONLY = ("/sites",)
_SITE_ADMIN = re.compile(
    r"/termStores?\b|/contentTypes|/columns|/externalColumns|/createdByUser|/lastModifiedByUser"
    r"|/getByPath|/getActivitiesByInterval|/getApplicableContentTypes|/permissions|/onenote"
    r"|/subscriptions"
)
# Too many operations for too little use, or not for a rep.
_LEFT_OUT = re.compile(
    r"/workbook/|/\$ref|/\$count|/\$value$|/extensions|/multiValueExtendedProperties"
    r"|/singleValueExtendedProperties|/thumbnails|/analytics|/retentionLabel|/tabs|/installedApps"
    r"|/primaryChannel|/schedule|/permissionGrants|/operations|/template|/photo"
)
_MAX_SEGMENTS = 7
_ABOUT, _FIELD = 300, 100
_METHODS = ("get", "post", "patch", "put", "delete")
# Words a rep would use for what an operation does, which its summary doesn't say.
HINTS: dict[str, str] = {
    "me.todo.lists.CreateTasks": "add create new task todo to-do reminder",
    "me.onlineMeetings.ListTranscripts": "meeting transcript transcripts notes what was said",
    "me.chats.ListMessages": "teams chat messages conversation",
    "sites.site.ListSite": "SharePoint sites find search team site intranet",
    "sites.lists.ListItems": "SharePoint list items rows entries",
    "sites.ListPages": "SharePoint pages news posts",
}


def main() -> None:
    with tempfile.NamedTemporaryFile(suffix=".yaml") as downloaded:
        urlretrieve(SOURCE, downloaded.name)
        loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
        with open(downloaded.name, encoding="utf-8") as source:
            document = cast(Json, yaml.load(source, Loader=loader))
    schemas: Json = document["components"]["schemas"]
    parameters: Json = document["components"].get("parameters", {})
    operations: list[Json] = []
    bodies: Json = {}
    for path, item in document["paths"].items():
        product = _product(path)
        if product is None or _LEFT_OUT.search(path) or path.count("/") > _MAX_SEGMENTS:
            continue
        if path.startswith(_READ_ONLY) and _SITE_ADMIN.search(path):
            continue
        methods = ("get",) if path.startswith(_READ_ONLY) else _METHODS
        for method in methods:
            operation = item.get(method)
            if not operation or "operationId" not in operation:
                continue
            entry = _operation(
                path, method, operation, item.get("parameters", []), product, parameters
            )
            body = _body(operation, schemas)
            if body:
                bodies[entry["id"]] = body
                entry["body"] = entry["id"]
            operations.append(entry)
    operations.sort(key=lambda entry: entry["id"])
    write_catalogue(OUT, {"operations": operations, "bodies": dict(sorted(bodies.items()))})
    print(f"wrote {len(operations)} Graph operations to {OUT}")


def _product(path: str) -> str | None:
    for product, prefixes in PRODUCTS:
        if any(path == prefix or path.startswith(prefix + "/") for prefix in prefixes):
            return product
    return None


def _operation(
    path: str, method: str, operation: Json, shared: list[Json], product: str, components: Json
) -> Json:
    parameters: Json = {}
    for parameter in [*shared, *operation.get("parameters", [])]:
        if "$ref" in parameter:
            parameter = components.get(str(parameter["$ref"]).rsplit("/", 1)[-1], {})
        if "name" not in parameter:
            continue
        parameters[parameter["name"]] = {
            "in": parameter.get("in", "query"),
            **({"required": True} if parameter.get("required") else {}),
            "about": short(parameter.get("description", ""), _FIELD),
        }
    operation_id = str(operation["operationId"])
    summary = operation.get("summary") or operation.get("description") or ""
    return {
        "id": operation_id,
        "method": method.upper(),
        "path": path,
        "product": product,
        "about": short(summary, _ABOUT),
        "parameters": parameters,
        **({"hints": HINTS[operation_id]} if operation_id in HINTS else {}),
    }


def _body(operation: Json, schemas: Json) -> Json:
    """One level of the request body: each field's type and what it is."""
    content = operation.get("requestBody", {}).get("content", {}).get("application/json", {})
    schema: Json = content.get("schema", {})
    if "$ref" in schema:
        schema = schemas.get(str(schema["$ref"]).rsplit("/", 1)[-1], {})
    properties: Json = {}
    for part in schema.get("allOf", [schema]):
        if "$ref" in part:
            part = schemas.get(str(part["$ref"]).rsplit("/", 1)[-1], {})
        properties |= part.get("properties", {})
    fields: Json = {}
    for name, described in list(properties.items())[:40]:
        kind = described.get("type") or str(described.get("$ref", "object")).rsplit(".", 1)[-1]
        if not isinstance(kind, str):
            kind = "object"
        fields[name] = field(kind, short(described.get("description", ""), _FIELD))
    return fields


if __name__ == "__main__":
    main()
