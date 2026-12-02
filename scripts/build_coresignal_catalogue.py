"""Builds atlas/integrations/catalogues/coresignal.json from Coresignal's published OpenAPI
description of its data API (`https://api.coresignal.com/cdapi/v2/openapi.json`): each method under
the API's base (`https://api.coresignal.com/cdapi/v2`), its id the name the description gives it
before its path (`search_base_jobs`), its path and query parameters (an object Coresignal takes as
query parameters, an enrich's `enrich_query`, spread into its fields), and its body's fields one
level down. Every method only reads: Coresignal's API changes nothing of the rep's.

Left out: the map from old job ids to new ones (`map_base_job_ids`), whose body is a bare list of
ids, and header parameters (`x-request-source`, which says which of Coresignal's own apps asks).

Run by hand when Coresignal's API changes (`uv run python scripts/build_coresignal_catalogue.py`),
and commit the result: Atlas never fetches it at runtime.
"""

from typing import cast

from catalogue_steps import (
    CATALOGUES,
    Json,
    about_text,
    check_unique_ids,
    fetched_json,
    field,
    parameter,
    resolved,
    short,
    write_catalogue,
)

OPENAPI = "https://api.coresignal.com/cdapi/v2/openapi.json"
OUT = CATALOGUES / "coresignal.json"

# The path every method's path starts with after the server's `/cdapi`: the API's base ends there.
VERSION = "/v2"
LEFT_OUT = frozenset({"map_base_job_ids"})
# Words a rep would use for what a method does, which Coresignal's don't say, by the kind of
# record its path names.
HINTS: dict[str, str] = {
    "company": "company companies firm organization business account",
    "employee": "people person employee profile who works",
    "job": "job jobs posting hiring vacancy opening",
    "post": "post posts social activity",
    "historical_headcount": "headcount growth employees over time",
    "agentic_search": "find search ask question",
}
_ABOUT, _FIELD = 300, 100


def main() -> None:
    described = fetched_json(OPENAPI)
    schemas = cast(Json, described["components"]["schemas"])
    operations: list[Json] = []
    for path, methods in cast(Json, described["paths"]).items():
        if not str(path).startswith(VERSION + "/"):
            raise SystemExit(f"Coresignal's {path} isn't under {VERSION}")
        for method, operation in cast(Json, methods).items():
            if method not in ("get", "post", "put", "patch", "delete"):
                continue
            entry = _entry(str(path).removeprefix(VERSION), method.upper(), operation, schemas)
            if entry["id"] not in LEFT_OUT:
                operations.append(entry)
    if not any(entry["id"] == "search_base_jobs" for entry in operations):
        raise SystemExit("Coresignal's description no longer has its job search")
    check_unique_ids(operations)
    operations.sort(key=lambda entry: entry["id"])
    write_catalogue(OUT, {"source": OPENAPI, "operations": operations})
    print(f"wrote {len(operations)} Coresignal methods to {OUT}")


def _entry(path: str, method: str, operation: Json, schemas: Json) -> Json:
    # FastAPI names each operation by its function, then its path and method.
    method_id = str(operation["operationId"]).split("_v2_")[0]
    entry: Json = {
        "id": method_id,
        "method": method,
        "path": path,
        "family": str((operation.get("tags") or [""])[0]),
        "about": about_text(
            str(operation.get("summary") or ""),
            operation.get("description") or "",
            skip=("|", "#", "-", "*"),
            limit=_ABOUT,
        ),
        "parameters": _parameters(operation, schemas),
        "reads": True,
    }
    body = _body(operation, schemas)
    if body:
        entry["body"] = body
    hints = " ".join(words for kind, words in HINTS.items() if kind in path)
    if hints:
        entry["hints"] = hints
    return entry


def _parameters(operation: Json, schemas: Json) -> Json:
    """Its path and query parameters; an object taken as query parameters spread into its own."""
    parameters: Json = {}
    for given in cast(list[Json], operation.get("parameters") or []):
        where = given.get("in")
        if where not in ("path", "query"):
            continue
        schema = resolved(cast(Json, given.get("schema") or {}), schemas)
        if schema.get("type") == "object" and schema.get("properties"):
            needed = set(cast(list[str], schema.get("required") or []))
            for name, inner in cast(Json, schema["properties"]).items():
                parameters[name] = _parameter("query", inner, name in needed, schemas)
            continue
        described = {"description": given.get("description"), **schema}
        parameters[given["name"]] = _parameter(
            str(where), described, bool(given.get("required")), schemas
        )
    return parameters


def _parameter(where: str, schema: Json, required: bool, schemas: Json) -> Json:
    about = short(str(schema.get("description") or ""), _FIELD)
    return parameter(where, _type(schema, schemas), about, required=required)


def _body(operation: Json, schemas: Json) -> Json:
    """One level of the request body: each field's type and what it is."""
    content = cast(Json, cast(Json, operation.get("requestBody") or {}).get("content") or {})
    asked = cast(Json, content.get("application/json") or {})
    schema = resolved(cast(Json, asked.get("schema") or {}), schemas)
    fields: Json = {}
    for name, described in cast(Json, schema.get("properties") or {}).items():
        about = short(str(cast(Json, described).get("description") or ""), _FIELD)
        fields[name] = field(_type(cast(Json, described), schemas), about)
    return fields


def _type(schema: Json, schemas: Json) -> str:
    """A schema's JSON type; the first of an `anyOf`'s or `oneOf`'s that isn't null, else
    string."""
    schema = resolved(schema, schemas)
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((k for k in cast(list[str], kind) if k != "null"), None)
    for either in ("anyOf", "oneOf"):
        if not kind and schema.get(either):
            kinds = [_type(part, schemas) for part in cast(list[Json], schema[either])]
            kind = next((k for k in kinds if k != "null"), None)
    if not kind and schema.get("enum"):
        kind = "string"
    return str(kind or "string")


if __name__ == "__main__":
    main()
