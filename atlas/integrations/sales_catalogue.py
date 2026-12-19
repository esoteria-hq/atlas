"""Complete pinned sales API operations, with their nested schemas and bounded route filling."""

import functools
import gzip
import json
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from jsonschema import Draft202012Validator

from atlas.integrations.api_catalogue import BadCall, Method, request
from atlas.integrations.app_actions import AppAction
from atlas.sales_policy import reads_operation

type Json = dict[str, Any]
type _Ref = tuple[str, str]
type _ComponentCache = dict[_Ref, tuple[Json, tuple[_Ref, ...]]]

_ROOT = Path(__file__).resolve().parent / "catalogues/sales"
_RESERVED_HEADERS = frozenset({"authorization", "host", "cookie", "x-api-key", "clay-api-key"})
_EXCLUSIVE_BOUNDS = (("minimum", "exclusiveMinimum"), ("maximum", "exclusiveMaximum"))
_VALIDATORS: OrderedDict[int, tuple[Json, Any]] = OrderedDict()
_MAX_VALIDATORS = 4096


def _validator_for(schema: Json) -> Any:
    key = id(schema)
    cached = _VALIDATORS.get(key)
    if cached is not None and cached[0] is schema:
        _VALIDATORS.move_to_end(key)
        return cached[1]
    validator = cast(Any, Draft202012Validator)(schema)
    _VALIDATORS[key] = (schema, validator)
    if len(_VALIDATORS) > _MAX_VALIDATORS:
        _VALIDATORS.popitem(last=False)
    return validator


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
        validator = _validator_for(self.schema)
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
        components = document["components"]
        component_cache: _ComponentCache = {}
        for entry in document["operations"]:
            operation_id = entry["id"]
            if operation_id in found:
                operation_id = operation_id + "_v2"
            reads = reads_operation(provider, entry["method"], entry["path"])
            found[operation_id] = _operation(
                entry,
                components,
                component_cache,
                operation_id=operation_id,
                reads=reads,
            )
    return found


def _parse_ref(reference: str, *, public: bool = False) -> _Ref:
    parts = reference.split("/")
    if len(parts) != 4 or parts[:2] != ["#", "components"]:
        label = "Unsupported public schema reference" if public else "Unsupported schema reference"
        raise ValueError(f"{label}: {reference}")
    return parts[2], parts[3]


def _reference(value: Json, components: Json) -> Json:
    if "$ref" not in value:
        return value
    group, name = _parse_ref(str(value["$ref"]), public=True)
    return cast(Json, components[group][name])


def _operation(
    entry: Json,
    components: Json,
    component_cache: _ComponentCache | None = None,
    *,
    operation_id: str | None = None,
    reads: bool | None = None,
) -> Operation:
    resolved_params = (_reference(p, components) for p in entry["parameters"])
    parameters = tuple(
        resolved
        for resolved in resolved_params
        if resolved.get("in") in {"path", "query", "header"}
        and resolved["name"].lower() not in _RESERVED_HEADERS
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
    schema = _with_references(schema, components, component_cache)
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
        entry["id"] if operation_id is None else operation_id,
        entry["method"],
        entry["path"],
        entry["about"],
        parameters,
        schema,
        entry["reads"] if reads is None else reads,
        content_type,
        scopes,
    )


def _with_references(
    schema: Json, components: Json, component_cache: _ComponentCache | None = None
) -> Json:
    cache: _ComponentCache = {} if component_cache is None else component_cache
    root_refs: list[_Ref] = []
    base = cast(Json, _normalize_and_refs(schema, root_refs))
    if not root_refs:
        return base
    definitions: dict[str, dict[str, Json]] = {}
    pending = root_refs
    while pending:
        key = pending.pop()
        group, name = key
        bucket = definitions.setdefault(group, {})
        if name in bucket:
            continue
        cached = cache.get(key)
        if cached is None:
            direct_refs: list[_Ref] = []
            normalized = cast(Json, _normalize_and_refs(components[group][name], direct_refs))
            cached = (normalized, tuple(direct_refs))
            cache[key] = cached
        bucket[name] = cached[0]
        if cached[1]:
            pending.extend(cached[1])
    if base is schema:
        base = dict(schema)
    base["components"] = definitions
    return base


def _normalize_dict(mapping: Json, refs: list[_Ref] | None) -> Json:
    if refs is not None and isinstance(reference := mapping.get("$ref"), str):
        refs.append(_parse_ref(reference))
    if "nullable" in mapping or "exclusiveMinimum" in mapping or "exclusiveMaximum" in mapping:
        return _normalize_special_dict(mapping, refs)
    copied: Json | None = None
    for k, v in mapping.items():
        if isinstance(v, (dict, list)):
            normalized = _normalize_and_refs(v, refs)
            if normalized is not v:
                if copied is None:
                    copied = dict(mapping)
                copied[k] = normalized
    return mapping if copied is None else copied


def _normalize_special_dict(mapping: Json, refs: list[_Ref] | None) -> Json:
    result: Json = {
        k: _normalize_and_refs(v, refs) if isinstance(v, (dict, list)) else v
        for k, v in mapping.items()
        if k != "nullable"
    }
    if mapping.get("nullable") and isinstance(result.get("type"), str):
        result["type"] = [result["type"], "null"]
    # OpenAPI 3.0's exclusive bounds are booleans, unlike JSON Schema 2020-12.
    for bound, key in _EXCLUSIVE_BOUNDS:
        if isinstance(result.get(key), bool):
            exclusive = result.pop(key)
            if exclusive and bound in result:
                result[key] = result.pop(bound)
    return result


def _normalize_list(items: list[Any], refs: list[_Ref] | None) -> list[Any]:
    copied: list[Any] | None = None
    for index, item in enumerate(items):
        if isinstance(item, (dict, list)):
            normalized = _normalize_and_refs(item, refs)
            if normalized is not item:
                if copied is None:
                    copied = list(items)
                copied[index] = normalized
    return items if copied is None else copied


def _normalize_and_refs(value: Any, refs: list[_Ref] | None) -> Any:
    if isinstance(value, dict):
        return _normalize_dict(cast(Json, value), refs)
    if isinstance(value, list):
        return _normalize_list(cast(list[Any], value), refs)
    return value
