"""Builds atlas/integrations/catalogues/tomba.json from Tomba's published OpenAPI description of its
API (`https://api.tomba.io/v1`), as its API reference pages carry it: each page at
`https://docs.tomba.io/api/<tag>` holds its methods with their parameters and request bodies.
(`https://docs.tomba.io/openapi.md` renders the same description as Markdown, but leaves out
every method's parameters.)

Left out: the methods an OAuth access token can't call (`/usage` and `/logs`: Tomba's
Authentication page), its MCP server (`/mcp`), and every `webhook_url`, which would have Tomba
send what it finds to another address. What Atlas never does (API keys, deletes, the bulk webhook
secret) stays in, for the apps table's sheet to name and refuse.

Run by hand when Tomba's API changes (`uv run python scripts/build_tomba_catalogue.py`), and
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
    fetched,
    field,
    parameter,
    schema_type,
    short,
    write_catalogue,
)

PAGES = "https://docs.tomba.io/api"
OUT = CATALOGUES / "tomba.json"

# The paths an OAuth access token can't call, and Tomba's MCP server.
LEFT_OUT = frozenset({"/usage", "/logs", "/logs/{logId}", "/mcp"})
# Parameters and body fields that send Tomba's answer to another address.
ELSEWHERE = frozenset({"webhook_url"})
# Words a rep would use for what a method does, which Tomba's don't say.
HINTS: dict[str, str] = {
    "EmailFinder": "find someone's work email address from their name and company",
    "DomainSearch": "emails at a company everyone who works there",
    "EmailVerifier": "check verify validate an email address deliverable bounce",
    "PhoneFinder": "find a phone number mobile",
    "Account": "my credits balance plan usage left",
    "getLeads": "my saved leads",
}
_ABOUT, _FIELD = 300, 100
_DATA = re.compile(r"window\.ZUDOKU_DATA=(\{.*?\});?</script>", re.S)


def main() -> None:
    tags = _navigation(_page("finder"))
    operations: list[Json] = []
    for tag in tags:
        for operation in _operations(_page(tag)):
            if operation["path"] not in LEFT_OUT:
                operations.append(_entry(operation))
    if not any(entry["id"] == "EmailFinder" for entry in operations):
        raise SystemExit("Tomba's pages no longer describe its email finder")
    check_unique_ids(operations)
    operations.sort(key=lambda entry: entry["id"])
    write_catalogue(OUT, {"source": PAGES, "operations": operations})
    reading = sum(entry["reads"] for entry in operations)
    print(f"wrote {len(operations)} Tomba methods ({reading} read) to {OUT}")


def _page(tag: str) -> list[Json]:
    """The queries a reference page carries, as its documentation site hands them to the page."""
    found = _DATA.search(fetched(f"{PAGES}/{tag}").decode())
    if found is None:
        raise SystemExit(f"Tomba's {tag} page no longer carries its API description")
    return cast(list[Json], json.loads(found[1])["queries"])


def _navigation(queries: list[Json]) -> list[str]:
    """Every tag of the API, by its page's name."""
    for query in queries:
        if str(query["queryKey"][0]).startswith("query GetNavigationOperations"):
            tags = cast(list[Json], query["state"]["data"]["schema"]["tags"])
            return [str(tag["slug"]) for tag in tags]
    raise SystemExit("Tomba's pages no longer list the API's tags")


def _operations(queries: list[Json]) -> list[Json]:
    for query in queries:
        if str(query["queryKey"][0]).startswith("query OperationsForTag"):
            return cast(list[Json], query["state"]["data"]["schema"]["tag"]["operations"])
    raise SystemExit("a Tomba page no longer carries its methods")


def _entry(operation: Json) -> Json:
    method = str(operation["method"]).upper()
    parameters: Json = {}
    for given in cast(list[Json], operation.get("parameters") or []):
        if given.get("in") not in ("path", "query") or given["name"] in ELSEWHERE:
            continue
        parameters[given["name"]] = parameter(
            given["in"],
            schema_type(given.get("schema") or {}),
            short(given.get("description") or "", _FIELD),
            required=bool(given.get("required")),
        )
    entry: Json = {
        "id": str(operation["operationId"]),
        "method": method,
        "path": str(operation["path"]),
        "family": "",
        "about": about_text(
            str(operation.get("summary") or ""),
            operation.get("description") or "",
            skip=("|", "#", "-", "*"),
            limit=_ABOUT,
        ),
        "parameters": parameters,
        "reads": method == "GET",
    }
    body = _body(operation)
    if body:
        entry["body"] = body
    if entry["id"] in HINTS:
        entry["hints"] = HINTS[entry["id"]]
    return entry


def _body(operation: Json) -> Json:
    """One level of the request body: each field's type and what it is."""
    asked = cast(Json, operation.get("requestBody") or {})
    content = cast(list[Json], asked.get("content") or [])
    schema = cast(Json, content[0].get("schema") or {}) if content else {}
    fields: Json = {}
    for name, described in cast(Json, schema.get("properties") or {}).items():
        if name in ELSEWHERE:
            continue
        about = short(described.get("description") or "", _FIELD)
        fields[name] = field(schema_type(described), about)
    return fields


if __name__ == "__main__":
    main()
