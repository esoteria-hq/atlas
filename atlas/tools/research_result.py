"""Bound public evidence while keeping its availability, charge and continuation readable."""

from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.saved import answered

# These fields are evidence about a read, not its potentially long source content.
_METADATA = frozenset(
    {
        "usage",
        "quota",
        "next_cursor",
        "availability",
        "coverage",
        "problems",
        "truncated",
        "index_notice",
        "cached",
        "unchanged",
        "cached_at",
        "credits_remaining",
        "requested_language",
        "language",
        "text_type",
        "unavailable_fields",
        "levels_truncated",
        "snapshot_at",
        "stale",
    }
)


def bounded(context: ToolContext, title: str, result: JsonObject, chars: int) -> JsonObject:
    shown = answered(context, title, result, chars)
    if "response" in shown:
        return shown["response"]
    return {**shown, **{key: value for key, value in result.items() if key in _METADATA}}
