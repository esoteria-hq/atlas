"""The strict JSON Atlas's side calls (offer replies, page suggestions, write-up parts) ask for and
read back: the parts of a strict schema, and an answer read as data, never instructions: each value
on one line and short, each date a day the calendar has, written year first; and whether a quote
is really in what it quotes."""

import json
import re
from collections.abc import Sequence
from datetime import date
from typing import Any, cast

from atlas.store.rolodex_rules import folded, quote_shows

shows = quote_shows

type Json = dict[str, Any]

# A quote shows something on its own with this many words, or this many characters.
_FEWEST_WORDS = 2
_FEWEST_CHARACTERS = 12
# A value longer than this is no field's value.
LONGEST_VALUE = 300

_DATE_SHAPE = re.compile(r"\d{4}-\d{2}-\d{2}")


class UnreadableAnswer(ValueError):
    """The model's answer isn't the JSON object asked for."""


def strict_object(**properties: Json) -> Json:
    """A strict JSON schema object: every property required, nothing else allowed."""
    return {
        "type": "object",
        "additionalProperties": False,
        "required": list(properties),
        "properties": properties,
    }


def text(nullable: bool = False) -> Json:
    return {"type": ["string", "null"] if nullable else "string"}


def choice(values: Sequence[str], nullable: bool = False) -> Json:
    if nullable:
        return {"type": ["string", "null"], "enum": [*values, None]}
    return {"type": "string", "enum": list(values)}


def maybe(schema: Json) -> Json:
    return {"anyOf": [schema, {"type": "null"}]}


def parsed(answer: str) -> Json:
    """The answer as a JSON object; raises UnreadableAnswer when it isn't one."""
    try:
        found = json.loads(answer)
    except ValueError as error:
        raise UnreadableAnswer(f"the answer isn't JSON: {error}") from error
    if not isinstance(found, dict):
        raise UnreadableAnswer("the answer isn't a JSON object")
    return cast(Json, found)


def items(value: object) -> list[Json]:
    """The objects of a list; nothing for anything else."""
    if not isinstance(value, list):
        return []
    return [cast(Json, item) for item in cast(list[object], value) if isinstance(item, dict)]


def one_line(value: object) -> str | None:
    """A string value on one line, None when absent, blank or too long to be one."""
    if not isinstance(value, str):
        return None
    line = " ".join(value.split())
    return line if line and len(line) <= LONGEST_VALUE else None


def is_date(value: str | None) -> bool:
    """Whether the value is a day the calendar has, written YYYY-MM-DD (never 2026-02-31)."""
    if value is None or not _DATE_SHAPE.fullmatch(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def quote_in(quote: str, text: str) -> bool:
    """Whether the words are in the text, whitespace and case folded, and are enough to show
    something on their own (a few words, or a phone or address's worth of characters)."""
    words = folded(quote)
    enough = len(words.split()) >= _FEWEST_WORDS or len(words) >= _FEWEST_CHARACTERS
    return enough and words in folded(text)
