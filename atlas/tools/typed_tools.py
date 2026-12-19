"""Pydantic-derived tool JSON schemas and boundary validation for strictly typed tools.

New tools declare a `BaseModel` for their parameters instead of hand-writing a JSON Schema dict
and probing `args.get(...)` with `isinstance(...)`. `schema_from_model` builds the flat OpenAI and
Anthropic-compatible schema, and `typed_handler` validates arguments once at the tool boundary.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from functools import lru_cache
from typing import Any, cast

from pydantic import BaseModel, ValidationError

from atlas.tools.declarations import Handler, JsonObject
from atlas.tools.tool_context import ToolContext


def _flatten_nullable(cleaned: dict[str, Any]) -> dict[str, Any]:
    """Flatten `anyOf: [{type: X}, {type: "null"}]` optional schemas to `{type: X}`."""
    any_of = cleaned.get("anyOf")
    if not isinstance(any_of, list):
        return cleaned
    branches = cast("list[Any]", any_of)
    if len(branches) != 2:
        return cleaned
    non_null = [branch for branch in branches if branch != {"type": "null"}]
    if len(non_null) != 1 or not isinstance(non_null[0], dict):
        return cleaned
    flattened: dict[str, Any] = dict(cast("dict[str, Any]", non_null[0]))
    for key, val in cleaned.items():
        if key not in ("anyOf", "default"):
            flattened[key] = val
    return flattened


def _resolve_node(node: Any, defs: dict[str, dict[str, Any]]) -> Any:
    if isinstance(node, list):
        return [_resolve_node(item, defs) for item in cast("list[Any]", node)]
    if not isinstance(node, dict):
        return node
    mapping = cast("dict[str, Any]", node)
    if "$ref" in mapping:
        ref_name = str(mapping["$ref"]).rsplit("/", 1)[-1]
        merged: dict[str, Any] = dict(defs[ref_name])
        merged.update({key: val for key, val in mapping.items() if key != "$ref"})
        return _resolve_node(merged, defs)
    cleaned: dict[str, Any] = {}
    for key, val in mapping.items():
        if key == "title":
            continue
        if key == "properties" and isinstance(val, dict):
            props = cast("dict[str, Any]", val)
            cleaned[key] = {
                prop_name: _resolve_node(prop_schema, defs)
                for prop_name, prop_schema in props.items()
            }
        else:
            cleaned[key] = _resolve_node(val, defs)
    if "const" in cleaned:
        cleaned["enum"] = [cleaned.pop("const")]
    return _flatten_nullable(cleaned)


class EmptyParams(BaseModel):
    """Parameter model for tools that accept no arguments."""


def _clone(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _clone(val) for key, val in cast("dict[str, Any]", value).items()}
    if isinstance(value, list):
        return [_clone(item) for item in cast("list[Any]", value)]
    return value


@lru_cache(maxsize=1024)
def _cached_parameters_from_model(params: type[BaseModel]) -> JsonObject:
    raw = params.model_json_schema()
    defs = cast("dict[str, dict[str, Any]]", raw.pop("$defs", {}))
    return cast("JsonObject", _resolve_node(raw, defs))


def parameters_from_model(params: type[BaseModel]) -> JsonObject:
    """Render a Pydantic `BaseModel` into a flat JSON Schema `parameters` object."""
    return cast("JsonObject", _clone(_cached_parameters_from_model(params)))


def schema_from_model(description: str, params: type[BaseModel]) -> JsonObject:
    """Build a tool `schema` dict (`description` and `parameters`) from a Pydantic model."""
    return {"description": description, "parameters": parameters_from_model(params)}


def typed_handler[P: BaseModel](
    params: type[P],
    handler: Callable[[P, ToolContext], str | Awaitable[str]],
) -> Handler:
    """Validate raw tool arguments once against `params` before invoking `handler`."""

    def wrapped(args: JsonObject, context: ToolContext) -> str | Awaitable[str]:
        try:
            parsed = params.model_validate(args)
        except ValidationError as error:
            details = "; ".join(
                f"{'.'.join(str(part) for part in err['loc']) or 'arguments'}: {err['msg']}"
                for err in error.errors()
            )
            return json.dumps(
                {"error": "Invalid tool arguments", "message": details}, ensure_ascii=False
            )
        return handler(parsed, context)

    return wrapped
