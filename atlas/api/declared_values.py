"""Bounded declared identity paths read JSON wrappers without guessing record ownership."""

from typing import Any, cast


def at(value: dict[str, Any], path: str) -> object:
    for root in (value, value.get("data")):
        current: object = root
        for part in path.split("."):
            if isinstance(current, dict):
                current = cast(dict[str, Any], current).get(part)
            elif isinstance(current, list) and part == "0" and current:
                current = cast(list[object], current)[0]
            else:
                current = None
                break
        if current is not None:
            return current
    return None
