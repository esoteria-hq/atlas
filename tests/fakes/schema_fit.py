"""Whether a value fits a JSON schema, in the subset strict structured output allows: what the fake
OpenAI holds a scripted reply to when a request asks for strict JSON
(`tests/fakes/fake_openai.py`)."""

from typing import Any, cast

type Json = dict[str, Any]


def misfit(value: object, schema: Json, at: str) -> str | None:
    """Why `value` doesn't fit `schema`, in the subset of JSON Schema strict output allows."""
    if "enum" in schema and value not in schema["enum"]:
        return f"{at} is {value!r}, not one of {schema['enum']}"
    allowed: object = schema.get("type")
    kinds = cast(list[str], allowed) if isinstance(allowed, list) else [allowed]
    kind = _json_type(value)
    if allowed is not None and kind not in kinds and not (kind == "integer" and "number" in kinds):
        return f"{at} is {kind}, not {allowed}"
    if isinstance(value, dict):
        found = cast(Json, value)
        fields: dict[str, Json] = schema.get("properties", {})
        missing = [name for name in schema.get("required", []) if name not in found]
        extra = [name for name in found if name not in fields]
        if missing or (extra and schema.get("additionalProperties") is False):
            return f"{at} lacks {missing} or has {extra} besides its properties"
        for name, field_value in found.items():
            why = misfit(field_value, fields.get(name, {}), f"{at}.{name}")
            if why is not None:
                return why
    if isinstance(value, list):
        for index, item in enumerate(cast(list[object], value)):
            why = misfit(item, schema.get("items", {}), f"{at}[{index}]")
            if why is not None:
                return why
    return None


def _json_type(value: object) -> str:
    match value:
        case None:
            return "null"
        case bool():
            return "boolean"
        case int():
            return "integer"
        case float():
            return "number"
        case str():
            return "string"
        case list():
            return "array"
        case _:
            return "object"
