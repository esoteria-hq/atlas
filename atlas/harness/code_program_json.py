"""Reading the loose JSON lines an outside coding program writes."""

import json
from typing import Any, cast

type JsonObject = dict[str, Any]


def parse_object(line: str) -> JsonObject | None:
    stripped = line.strip()
    if not stripped.startswith("{"):
        return None
    try:
        parsed: object = json.loads(stripped)
    except ValueError:
        return None
    return cast(JsonObject, parsed) if isinstance(parsed, dict) else None


def as_dict(value: object) -> JsonObject | None:
    return cast(JsonObject, value) if isinstance(value, dict) else None


def as_list(value: object) -> list[object]:
    return cast(list[object], value) if isinstance(value, list) else []


def text_at(obj: JsonObject, key: str) -> str:
    val = obj.get(key)
    return val if isinstance(val, str) else ""


def text_in(value: object) -> str:
    if value is None or isinstance(value, str):
        return value or ""
    if isinstance(value, dict):
        obj = cast(JsonObject, value)
        for key in ("text", "output", "stdout", "message"):
            if text := text_at(obj, key):
                return text
        if obj.get("content") is not None:
            return text_in(obj["content"])
        return json.dumps(obj, ensure_ascii=False)
    if isinstance(value, list):
        return "\n".join(p for item in cast(list[object], value) if (p := text_in(item)))
    return str(value)
