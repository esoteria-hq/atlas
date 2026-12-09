"""Reading a tool call's arguments the way the model sends them: text trimmed (or kept exactly,
for a file's content), lists that may come as one comma-separated string, counts, flags, times in
the user's timezone."""

from datetime import datetime, tzinfo
from typing import Any, cast

from atlas.store.card_recipients import entries

type JsonObject = dict[str, Any]


def text(args: JsonObject, name: str) -> str | None:
    """The argument as trimmed text; None when it is missing, blank or not text."""
    value = args.get(name)
    return value.strip() or None if isinstance(value, str) else None


def exact_text(args: JsonObject, name: str) -> str | None:
    """The argument exactly as sent, spaces and line breaks kept (a file's content, the text an
    edit replaces); None when it is missing or not text."""
    value = args.get(name)
    return value if isinstance(value, str) else None


def flag(args: JsonObject, name: str) -> bool:
    """Whether the argument is true; anything else, or nothing, is false."""
    return args.get(name) is True


def addresses(args: JsonObject, name: str) -> list[str]:
    """A list of addresses, also from one comma-separated string; empty when missing."""
    value = args.get(name)
    if isinstance(value, str):
        given: list[object] = list(value.split(","))
    elif isinstance(value, list):
        given = cast(list[object], value)
    else:
        given = []
    return [str(address).strip() for address in given if str(address).strip()]


def recipients(args: JsonObject, name: str) -> list[str]:
    """A To, Cc, Bcc or guest list, one entry a person, as a list or one string whose entries may
    each join many people with "," or ";" as a mail app's To box takes them
    (`card_recipients.entries`); empty when missing."""
    value: object = args.get(name)
    given: list[object] = (
        [value]
        if isinstance(value, str)
        else cast(list[object], value)
        if isinstance(value, list)
        else []
    )
    return entries([each for each in given if isinstance(each, str)])


def whole_number(args: JsonObject, name: str, default: int) -> int:
    """A whole number 0 or more (an offset, a number of lines around), also as `201.0` or
    `"201"`; `default` when missing or not one."""
    value = _whole(args.get(name))
    return value if value is not None and value >= 0 else default


def count(args: JsonObject, name: str, default: int, *, at_most: int | None = None) -> int:
    """A positive whole number, also as `20.0` or `"20"`, `default` when missing or not one,
    capped at `at_most`."""
    value = _whole(args.get(name))
    wanted = value if value is not None and value > 0 else default
    return min(wanted, at_most) if at_most is not None else wanted


def _whole(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        stripped = value.strip()
        body = stripped[1:] if stripped.startswith("-") else stripped
        if body.isascii() and body.isdigit():
            return int(stripped)
        return None
    return value if isinstance(value, int) else None


class BadMoment(ValueError):
    """A time argument that isn't one; the message says how to give it."""


def moment(args: JsonObject, name: str, zone: tzinfo) -> datetime | None:
    """A day or a time (ISO 8601) in `zone` unless it names its own offset; None when missing.
    Raises BadMoment for anything else."""
    value = text(args, name)
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as error:
        raise BadMoment(
            "Give after and before as YYYY-MM-DD or YYYY-MM-DDTHH:MM, in the user's timezone."
        ) from error
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=zone)
