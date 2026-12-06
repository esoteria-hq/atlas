"""Builds atlas/integrations/catalogues/nutshell.json from Nutshell's published OpenAPI description
of its REST API (`https://app.nutshell.com/rest`), one description per method.

Run by hand when Nutshell's API changes (`uv run python scripts/build_nutshell_catalogue.py`),
and commit the result: Atlas never fetches it at runtime.
"""

import json
import re
from typing import cast

from catalogue_steps import (
    CATALOGUES,
    Json,
    check_unique_ids,
    fetched,
    field,
    parameter,
    resolved,
    short,
    write_catalogue,
)

INDEX = "https://developers.nutshell.com/llms.txt"
OUT = CATALOGUES / "nutshell.json"

# Words a summary has that an id leaves out.
FILLER = frozenset({"a", "an", "the", "by", "its"})
# Words a user would use for what a method touches: Nutshell's accounts are companies, leads deals.
HINTS: dict[str, str] = {
    "accounts": "company companies organization business",
    "contacts": "people person contact",
    "leads": "deal deals opportunity opportunities sale",
    "stagesets": "pipeline pipelines",
    "stages": "pipeline stage",
    "activities": "meeting call activity logged",
    "todos": "my tasks to do due",
}
_ABOUT, _FIELD = 300, 100


def main() -> None:
    pages = re.findall(
        r"\((https://developers\.nutshell\.com/reference/[0-9a-f]+\.md)\)",
        fetched(INDEX).decode(),
    )
    operations: list[Json] = []
    for page in dict.fromkeys(pages):
        described = _described(fetched(page).decode(), page)
        for path, methods in cast(Json, described["paths"]).items():
            for method, operation in cast(Json, methods).items():
                operations.append(_entry(str(path), method.upper(), operation, described))
    _name_apart(operations)
    if not any(entry["id"] == "getListOfLeads" for entry in operations):
        raise SystemExit("Nutshell's description no longer lists its leads")
    check_unique_ids(operations)
    operations.sort(key=lambda entry: entry["id"])
    write_catalogue(OUT, {"source": INDEX, "operations": operations})
    reading = sum(entry["reads"] for entry in operations)
    print(f"wrote {len(operations)} Nutshell methods ({reading} read) to {OUT}")


def _described(page: str, url: str) -> Json:
    found = re.search(r"```json\n(.*?)\n```", page, re.S)
    if found is None:
        raise SystemExit(f"Nutshell's {url} no longer carries its OpenAPI description")
    return cast(Json, json.loads(found[1]))


def _entry(path: str, method: str, operation: Json, described: Json) -> Json:
    summary = str(operation.get("summary") or "").strip().rstrip(".")
    entry: Json = {
        "id": _id(summary),
        "method": method,
        "path": path,
        "family": str((operation.get("tags") or [""])[0]),
        "about": _about(summary, str(operation.get("description") or "")),
        "parameters": _parameters(operation),
        "reads": method == "GET",
    }
    entry |= _body(path, operation, described)
    hints = HINTS.get(path.strip("/").split("/")[0])
    if hints:
        entry["hints"] = hints
    return entry


def _id(summary: str) -> str:
    summary = re.sub(r"\s+by (the |its )?ID$", "", summary.replace("'s ", " "))
    words = [word for word in re.findall(r"[A-Za-z0-9]+", summary) if word.lower() not in FILLER]
    return words[0].lower() + "".join(word[:1].upper() + word[1:] for word in words[1:])


def _name_apart(operations: list[Json]) -> None:
    ids = [entry["id"] for entry in operations]
    for entry in operations:
        if ids.count(entry["id"]) > 1:
            verb, rest = re.match(r"([a-z]+)(.*)", entry["id"]).groups()  # pyright: ignore[reportOptionalMemberAccess] - every entry id is a verb then the rest; a miss fails the build
            first = str(entry["path"]).strip("/").split("/")[0]
            entry["id"] = f"{verb}{first[:1].upper()}{first[1:]}{rest}"


def _parameters(operation: Json) -> Json:
    parameters: Json = {}
    for given in cast(list[Json], operation.get("parameters") or []):
        if given.get("in") not in ("path", "query"):
            continue
        schema = cast(Json, given.get("schema") or {})
        about = _plain(str(given.get("description") or schema.get("description") or ""))
        parameters[given["name"]] = parameter(
            given["in"], _type(schema), short(about, _FIELD), required=bool(given.get("required"))
        )
    return parameters


def _body(path: str, operation: Json, described: Json) -> Json:
    content = cast(Json, cast(Json, operation.get("requestBody") or {}).get("content") or {})
    if not content:
        return {}
    schemas = cast(Json, cast(Json, described.get("components") or {}).get("schemas") or {})
    kind, asked = next(iter(content.items()))
    schema = resolved(cast(Json, cast(Json, asked).get("schema") or {}), schemas)
    if schema.get("type") == "array":
        each = _fields_of(cast(Json, schema.get("items") or {}), schemas)
        patching = each == "op, path, value"
        name = "operations" if patching else path.rstrip("/").rsplit("/", 1)[-1]
        what = "JSON Patch operations, each {op, path, value}" if patching else f"each with {each}"
        about = short(f"{what}. {_plain(str(operation.get('description') or ''))}", _ABOUT)
        return {
            "body": {name: f"array: {about}"},
            "whole_body": name,
            "content_type": kind if "/" in kind else "application/json",
        }
    fields: Json = {}
    for name, inner in cast(Json, schema.get("properties") or {}).items():
        inner = resolved(cast(Json, inner), schemas)
        about = _plain(str(inner.get("description") or ""))
        if inner.get("type") == "array" and inner.get("items"):
            items = _fields_of(cast(Json, inner["items"]), schemas)
            about = f"{about} Each with {items}." if items else about
        fields[name] = field(_type(inner), short(about, _FIELD * 3))
    return {"body": fields} if fields else {}


def _fields_of(schema: Json, schemas: Json) -> str:
    names = list(cast(Json, resolved(schema, schemas).get("properties") or {}))
    return ", ".join(names)


def _type(schema: Json) -> str:
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((k for k in cast(list[str], kind) if k != "null"), None)
    if not kind and "properties" in schema:
        kind = "object"
    return str(kind or "string")


def _about(summary: str, description: str) -> str:
    plain = _plain(description)
    return short(f"{summary}. {plain}" if plain else summary, _ABOUT)


def _plain(text: str) -> str:
    text = re.sub(r"<br\s*/?>", " ", text)
    return re.sub(r"<[^>]+>", "", text)


if __name__ == "__main__":
    main()
