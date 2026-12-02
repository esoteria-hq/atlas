"""Builds atlas/integrations/catalogues/google.json from Google's Discovery documents: every method
of the Workspace APIs Atlas connects, as `SearchGoogleMethods` and `RunGoogleMethod` read them.

Run by hand when Google's APIs change (`uv run python scripts/build_google_catalogue.py`), and
commit the result: Atlas never fetches it at runtime, so tests and the server see the same one.
"""

import json
import urllib.request
from typing import cast

from catalogue_steps import CATALOGUES, Json, field, short, write_catalogue

OUT = CATALOGUES / "google.json"

# Each API, its version, and the product the rep ticks for it on Google's consent page.
APIS: dict[str, tuple[str, str]] = {
    "gmail": ("v1", "Gmail"),
    "calendar": ("v3", "Calendar"),
    "drive": ("v3", "Drive"),
    "docs": ("v1", "Drive"),
    "sheets": ("v4", "Drive"),
    "slides": ("v1", "Drive"),
    "people": ("v1", "Contacts"),
    "tasks": ("v1", "Tasks"),
    "meet": ("v2", "Meet"),
    "chat": ("v1", "Chat"),
    "forms": ("v1", "Forms"),
}
# Words a rep would use for what a generic method does, which its own description doesn't say.
HINTS: dict[str, str] = {
    "sheets.spreadsheets.batchUpdate": (
        "format formatting bold italic colour color font style borders merge sort filter add"
        " sheet tab rename insert delete rows columns resize width conditional chart protect"
    ),
    "sheets.spreadsheets.values.update": "write cells edit set value values",
    "sheets.spreadsheets.values.append": "add row rows append log",
    "docs.documents.batchUpdate": (
        "edit write insert text replace format formatting bold heading style table image"
        " bullets paragraph"
    ),
    "slides.presentations.batchUpdate": (
        "edit add slide insert text image shape table format formatting replace move"
    ),
    "drive.permissions.create": "share sharing give access invite collaborator",
    "gmail.users.messages.modify": "label mark read unread star archive",
    "tasks.tasks.insert": "add create new task todo to-do reminder",
    "forms.forms.responses.list": "answers submissions results replies",
}
_INDEX = "https://www.googleapis.com/discovery/v1/apis?preferred=true"
_DESCRIPTION, _PARAMETER, _FIELD = 300, 160, 100


def main() -> None:
    index = _fetch(_INDEX)
    urls = {item["name"]: item["discoveryRestUrl"] for item in index["items"]}
    apis: Json = {}
    methods: list[Json] = []
    schemas: Json = {}
    for name, (version, product) in APIS.items():
        document = _fetch(urls[name])
        assert document["version"] == version, f"{name} is {document['version']}, not {version}"
        apis[name] = {"version": version, "product": product, "title": document.get("title", name)}
        base = document["rootUrl"] + document.get("servicePath", "")
        for method in _methods(document.get("resources", {})):
            methods.append(_method(name, base, method))
            request = method.get("request", {}).get("$ref")
            if request:
                schemas[f"{name}.{request}"] = _schema(document["schemas"].get(request, {}))
    methods.sort(key=lambda method: method["id"])
    write_catalogue(
        OUT, {"apis": apis, "methods": methods, "schemas": dict(sorted(schemas.items()))}
    )
    print(f"wrote {len(methods)} methods of {len(apis)} APIs to {OUT}")


def _fetch(url: str) -> Json:
    with urllib.request.urlopen(url, timeout=60) as response:
        return cast(Json, json.load(response))


def _methods(resources: Json) -> list[Json]:
    found: list[Json] = []
    for resource in resources.values():
        found.extend(resource.get("methods", {}).values())
        found.extend(_methods(resource.get("resources", {})))
    return found


def _method(api: str, base: str, method: Json) -> Json:
    parameters = {
        name: {
            "in": parameter.get("location", "query"),
            "type": parameter.get("type", "string"),
            **({"required": True} if parameter.get("required") else {}),
            **({"repeated": True} if parameter.get("repeated") else {}),
            "about": short(parameter.get("description", ""), _PARAMETER),
        }
        for name, parameter in method.get("parameters", {}).items()
    }
    request = method.get("request", {}).get("$ref")
    return {
        "id": method["id"],
        "api": api,
        "method": method["httpMethod"],
        "url": base + method["path"],
        "about": short(method.get("description", ""), _DESCRIPTION),
        "parameters": parameters,
        **({"body": f"{api}.{request}"} if request else {}),
        **({"hints": HINTS[method["id"]]} if method["id"] in HINTS else {}),
    }


def _schema(schema: Json) -> Json:
    """One level of a request body: each field's type and what it is."""
    fields: Json = {}
    for name, described in schema.get("properties", {}).items():
        kind = described.get("type") or described.get("$ref", "object")
        if kind == "array":
            items = described.get("items", {})
            kind = f"array of {items.get('type') or items.get('$ref', 'object')}"
        fields[name] = field(kind, short(described.get("description", ""), _FIELD))
    return fields


if __name__ == "__main__":
    main()
