"""Builds atlas/integrations/catalogues/fullenrich.json from FullEnrich's published OpenAPI
description of its API v2 (`https://docs.fullenrich.com/api/v2/reference/openapi.yaml`): each
method under the API's base (`https://app.fullenrich.com/api/v2`), its id the description's
`operationId`, its path and query parameters, and its JSON body's fields one level down, a list of
objects showing what each holds (an enrichment's contacts and the fields each asks for).

Left out: every `webhook_url` and `webhook_events` field (they have FullEnrich send its results to
another address); results are read by polling instead.

Run by hand when FullEnrich's API changes (`uv run python scripts/build_fullenrich_catalogue.py`),
and commit the result: Atlas never fetches it at runtime.
"""

import re
from typing import cast

import yaml
from catalogue_steps import (
    CATALOGUES,
    Json,
    check_unique_ids,
    fetched,
    field,
    parameter,
    write_catalogue,
)

OPENAPI = "https://docs.fullenrich.com/api/v2/reference/openapi.yaml"
OUT = CATALOGUES / "fullenrich.json"

# Body fields that send FullEnrich's results elsewhere.
LEFT_OUT_FIELDS = frozenset({"webhook_url", "webhook_events"})
# Searches and lookups change nothing (they spend credits on what they return); starting an
# enrichment or a reverse lookup starts a job.
READING_POSTS = frozenset(
    {"postPeopleSearch", "postCompanySearch", "postPeopleLookup", "postCompanyLookup"}
)
# Words a rep would use for what a method does, which FullEnrich's don't say.
HINTS: dict[str, str] = {
    "postContactBulkEnrich": "find someone's work email personal email mobile phone number"
    " enrich contacts",
    "GetContactBulkEnrichByID": "enrichment result status found emails phones",
    "postContactBulkReverseEmail": "who is behind this email person profile reverse lookup",
    "GetContactBulkReverseEmailByID": "reverse lookup result status",
    "postPeopleSearch": "prospects leads people who work at a company by job title",
    "postCompanySearch": "companies firms accounts by industry size location",
    "postPeopleLookup": "one person profile by linkedin url or name",
    "postCompanyLookup": "one company profile by domain or linkedin url",
    "getAccountCredits": "my credits balance left",
}
# What a method's description leaves out that Atlas's model needs: how a job's results are read.
MORE: dict[str, str] = {
    "postContactBulkEnrich": "Starts a job of up to 100 contacts, each named by first_name,"
    " last_name and domain or company_name, or by linkedin_url, and answers its enrichment_id:"
    " read its results with GetContactBulkEnrichByID until its status is FINISHED",
    "postContactBulkReverseEmail": "Starts a job of up to 100 emails and answers its"
    " enrichment_id: read its results with GetContactBulkReverseEmailByID until its status is"
    " FINISHED",
}
_ABOUT, _FIELD = 400, 240


def main() -> None:
    described = cast(Json, yaml.safe_load(fetched(OPENAPI)))
    schemas = cast(Json, described["components"]["schemas"])
    operations: list[Json] = []
    for path, methods in cast(Json, described["paths"]).items():
        for method, operation in cast(Json, methods).items():
            if method in ("get", "post", "put", "patch", "delete"):
                operations.append(_entry(str(path), method.upper(), operation, schemas))
    if not any(entry["id"] == "postContactBulkEnrich" for entry in operations):
        raise SystemExit("FullEnrich's description no longer has its enrichment")
    check_unique_ids(operations)
    operations.sort(key=lambda entry: entry["id"])
    write_catalogue(OUT, {"source": OPENAPI, "operations": operations})
    print(f"wrote {len(operations)} FullEnrich methods to {OUT}")


def _entry(path: str, method: str, operation: Json, schemas: Json) -> Json:
    method_id = str(operation["operationId"])
    entry: Json = {
        "id": method_id,
        "method": method,
        "path": path,
        "family": "",
        "about": _about(operation, MORE.get(method_id, "")),
        "parameters": _parameters(operation),
        "reads": method == "GET" or method_id in READING_POSTS,
    }
    body = _body(operation, schemas)
    if body:
        entry["body"] = body
    if method_id in HINTS:
        entry["hints"] = HINTS[method_id]
    return entry


def _about(operation: Json, more: str) -> str:
    """Its summary, its description and what more Atlas says of it, as sentences."""
    parts = (str(operation.get("summary") or ""), str(operation.get("description") or ""), more)
    said = [_short(part, _ABOUT) for part in parts if part.strip()]
    return _short(" ".join(f"{part}." for part in said), _ABOUT)


def _parameters(operation: Json) -> Json:
    parameters: Json = {}
    for given in cast(list[Json], operation.get("parameters") or []):
        where = given.get("in")
        if where not in ("path", "query"):
            continue
        schema = cast(Json, given.get("schema") or {})
        parameters[str(given["name"])] = parameter(
            str(where),
            str(schema.get("type") or "string"),
            _short(str(given.get("description") or ""), _FIELD),
            required=bool(given.get("required")),
        )
    return parameters


def _body(operation: Json, schemas: Json) -> Json:
    """The request body's fields, one level, each "type: what it is" (cut short) and what each item
    of a list holds (whole), less those left out."""
    content = cast(Json, cast(Json, operation.get("requestBody") or {}).get("content") or {})
    asked = cast(Json, content.get("application/json") or {})
    schema = _resolved(cast(Json, asked.get("schema") or {}), schemas)
    fields: Json = {}
    for name, described in cast(Json, schema.get("properties") or {}).items():
        if name in LEFT_OUT_FIELDS:
            continue
        described = _resolved(cast(Json, described), schemas)
        about = _short(str(described.get("description") or ""), _FIELD)
        words = "; ".join(part for part in (about, _each(described, schemas)) if part)
        fields[name] = field(str(described.get("type") or "string"), words)
    return fields


def _each(listed: Json, schemas: Json) -> str:
    """What each item of a list of objects holds, as `each {a, b, c: [x | y]}`; empty for any
    other field."""
    items = _resolved(cast(Json, listed.get("items") or {}), schemas)
    if listed.get("type") != "array" or not items.get("properties"):
        return ""
    shown: list[str] = []
    for name, inner in cast(Json, items["properties"]).items():
        inner = _resolved(cast(Json, inner), schemas)
        values = cast(
            list[str],
            _resolved(cast(Json, inner.get("items") or {}), schemas).get("enum")
            or inner.get("enum")
            or [],
        )
        shown.append(f"{name}: [{' | '.join(values)}]" if values else str(name))
    return "each {" + ", ".join(shown) + "}"


def _resolved(schema: Json, schemas: Json) -> Json:
    if "$ref" in schema:
        return _resolved(cast(Json, schemas[str(schema["$ref"]).rsplit("/", 1)[-1]]), schemas)
    return schema


def _short(text: str, limit: int) -> str:
    """`catalogue_steps.short`, less a closing full stop and with a Markdown link as its words:
    FullEnrich's descriptions carry both, and `_about` adds its own full stops."""
    flat = re.sub(r"\s+", " ", str(text)).strip().removesuffix(".").strip()
    flat = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", flat)
    return flat if len(flat) <= limit else flat[: limit - 1].rstrip() + "…"


if __name__ == "__main__":
    main()
