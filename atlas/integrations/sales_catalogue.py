"""Complete pinned sales API operations, with their nested schemas and bounded route filling."""

import functools
import gzip
import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, cast

from jsonschema import Draft202012Validator

from atlas.integrations.api_catalogue import BadCall, Method, request
from atlas.integrations.app_actions import AppAction
from atlas.sales_policy import reads_operation

type Json = dict[str, Any]

_ROOT = Path(__file__).resolve().parent / "catalogues/sales"
_RESERVED_HEADERS = frozenset({"authorization", "host", "cookie", "x-api-key", "clay-api-key"})


@dataclass(frozen=True)
class Operation:
    id: str
    method: str
    path: str
    about: str
    parameters: tuple[Json, ...]
    schema: Json
    reads: bool
    content_type: str = "application/json"
    scopes: tuple[str, ...] = ()

    def action(self) -> AppAction:
        return AppAction(self.id, self.about, self.schema, hints=self.path)

    def binary_fields(self) -> frozenset[str]:
        body = self.schema["properties"].get("body", {})
        while "$ref" in body:
            body = _reference(body, self.schema.get("components", {}))
        return frozenset(
            name
            for name, field in body.get("properties", {}).items()
            if field.get("format") == "binary"
        )

    def arguments(self, arguments: Json) -> tuple[str, Json, Json, Any]:
        """Validate the entire call before filling its route; never accept an arbitrary URL."""
        validator = cast(Any, Draft202012Validator)(self.schema)
        error = next(validator.iter_errors(arguments), None)
        if error:
            raise BadCall(f"{self.id}: {error.message}")
        parameters = cast(Json, arguments.get("parameters", {}))
        fields = {p["name"]: p for p in self.parameters if p["in"] != "header"}
        method = Method(
            self.id, self.method, self.path, self.about, fields, None, "", "", self.reads, None
        )
        url, query = request(method, {k: v for k, v in parameters.items() if k in fields})
        headers = {
            p["name"]: str(parameters[p["name"]])
            for p in self.parameters
            if p["in"] == "header" and p["name"] in parameters
        }
        return url, _query(query, self.parameters), headers, arguments.get("body")


def _query(query: Json, parameters: tuple[Json, ...]) -> Json:
    result: Json = {}
    for parameter in parameters:
        name = parameter["name"]
        if name not in query:
            continue
        value = query[name]
        style = parameter.get("style", "form")
        if isinstance(value, list) and not parameter.get("explode", style == "form"):
            separator = {"spaceDelimited": " ", "pipeDelimited": "|"}.get(style, ",")
            result[name] = separator.join(str(v) for v in cast(list[Any], value))
        elif isinstance(value, dict) and style == "form":
            if parameter.get("explode", True):
                result.update(cast(Json, value))
            else:
                result[name] = ",".join(
                    str(part) for pair in cast(Json, value).items() for part in pair
                )
        else:
            result[name] = value
    return result


@functools.cache
def operations(provider: str) -> dict[str, Operation]:
    if provider == "salesforce":
        from atlas.integrations.salesforce_catalogue import operations as salesforce_operations

        return salesforce_operations()
    gz_path = _ROOT / f"{provider}.json.gz"
    if gz_path.is_file():
        catalogue: Json = json.loads(gzip.decompress(gz_path.read_bytes()))
    else:
        catalogue = json.loads((_ROOT / f"{provider}.json").read_text(encoding="utf-8"))
    found: dict[str, Operation] = {}
    for document in catalogue["documents"]:
        for entry in document["operations"]:
            operation = _operation(entry, document["components"])
            if operation.id in found:
                operation = _operation(
                    {**entry, "id": operation.id + "_v2"}, document["components"]
                )
            found[operation.id] = replace(
                operation, reads=reads_operation(provider, operation.method, operation.path)
            )
    return found


def _reference(value: Json, components: Json) -> Json:
    if "$ref" not in value:
        return value
    path = str(value["$ref"]).split("/")
    if len(path) != 4 or path[:2] != ["#", "components"]:
        raise ValueError(f"Unsupported public schema reference: {value['$ref']}")
    return cast(Json, components[path[2]][path[3]])


def _operation(entry: Json, components: Json) -> Operation:
    parameters = tuple(
        _reference(p, components)
        for p in entry["parameters"]
        if _reference(p, components).get("in") in {"path", "query", "header"}
        and _reference(p, components)["name"].lower() not in _RESERVED_HEADERS
    )
    properties = {p["name"]: p.get("schema", {"type": "string"}) for p in parameters}
    required = [p["name"] for p in parameters if p.get("required") or p["in"] == "path"]
    schema: Json = {
        "type": "object",
        "properties": {
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
                "additionalProperties": False,
            }
        },
        "additionalProperties": False,
    }
    if required:
        schema["required"] = ["parameters"]
    body = _reference(entry["requestBody"], components)
    content = body.get("content", {})
    content_type = next(
        (
            kind
            for kind in (
                "application/json",
                "multipart/form-data",
                "application/x-www-form-urlencoded",
            )
            if kind in content
        ),
        next(iter(content), "application/json"),
    )
    if content:
        schema["properties"]["body"] = content[content_type].get("schema", {})
        if body.get("required"):
            schema.setdefault("required", []).append("body")
    schema = _with_references(schema, components)
    scopes = tuple(
        sorted(
            {
                scope
                for requirement in entry.get("security", [])
                for values in requirement.values()
                for scope in values
            }
        )
    )
    return Operation(
        entry["id"],
        entry["method"],
        entry["path"],
        entry["about"],
        parameters,
        schema,
        entry["reads"],
        content_type,
        scopes,
    )


def _with_references(schema: Json, components: Json) -> Json:
    definitions: Json = {}
    pending: list[Any] = [schema]
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            value = cast(Json, value)
            reference = value.get("$ref")
            if isinstance(reference, str):
                parts = reference.split("/")
                if len(parts) != 4 or parts[:2] != ["#", "components"]:
                    raise ValueError(f"Unsupported schema reference: {reference}")
                group, name = parts[2:]
                if name not in definitions.setdefault(group, {}):
                    described = components[group][name]
                    definitions[group][name] = described
                    pending.append(described)
            pending.extend(value.values())
        elif isinstance(value, list):
            pending.extend(cast(list[Any], value))
    return _nullable({**schema, **({"components": definitions} if definitions else {})})


def _nullable(value: Any) -> Any:
    if isinstance(value, dict):
        value = cast(Json, value)
        result: Json = {k: _nullable(v) for k, v in value.items() if k != "nullable"}
        if value.get("nullable") and "type" in result and isinstance(result["type"], str):
            result["type"] = [result["type"], "null"]
        # OpenAPI 3.0's exclusive bounds are booleans, unlike JSON Schema 2020-12.
        for bound in ("minimum", "maximum"):
            key = "exclusive" + bound.title()
            if isinstance(result.get(key), bool):
                exclusive = result.pop(key)
                if exclusive and bound in result:
                    result[key] = result.pop(bound)
        return result
    return [_nullable(v) for v in cast(list[Any], value)] if isinstance(value, list) else value
