"""Whether a Trace holds an Admin's words (`atlas trace list --grep`), case-insensitively: in the
values a model call's stored output holds (its answer, its tool calls' names and arguments, its
reasoning; never the keys they are stored under), and in a text stored as written or as JSON, its
letters escaped or not. SQL `LIKE` finds the rows that may hold the words, fast; a function
registered on the connection then confirms each row it found in Python."""

import functools
import json
import re
import sqlite3
from typing import Any, cast

_TEXT_HOLDS = "trace_text_holds"
_ANSWER_HOLDS = "trace_answer_holds"
# A JSON escape of one UTF-16 unit, as `json.dumps` writes a letter beyond ASCII.
_ESCAPED_UNIT = re.compile(r"\\u([0-9a-fA-F]{4})")


def register(database: sqlite3.Connection) -> None:
    """Make the connection able to run `text_holding` and `answer_holding`; again is harmless."""
    database.create_function(_TEXT_HOLDS, 2, _text_holds, deterministic=True)
    database.create_function(_ANSWER_HOLDS, 2, _answer_holds, deterministic=True)


_LIKE = "LIKE ? ESCAPE '\\'"
# A call's output as `traces.ended` stores it, with nothing in its values: words found in it may
# be in every output's keys, so the output whole can't tell which calls hold them.
_EMPTY_OUTPUT = json.dumps(
    {
        "text": "",
        "tool_calls": [],
        "reasoning_items": 0,
        "reasoning": [],
        "reasoning_unavailable": False,
    }
).lower()


def text_holding(column: str, words: str) -> tuple[str, list[object]]:
    """A clause true when `column`, a text stored as written or as JSON, holds `words`, and the
    values it binds."""
    return _confirmed(f"{column} {_LIKE}", f"{_TEXT_HOLDS}({column}, ?)"), [_loose(words), words]


def answer_holding(column: str, words: str) -> tuple[str, list[object]]:
    """A clause true when `column`, a model call's stored output, holds `words` in a value, and
    the values it binds. SQLite reads the output's strings (all but its tool calls' ids) once,
    after a match on the output whole unless the words are in its keys, so a word only a key
    holds (such as `reasoning`) never reaches Python."""
    loose = _loose(words)
    whole = "" if words.lower() in _EMPTY_OUTPUT else f"{column} {_LIKE} AND "
    found = (
        f"{whole}EXISTS (SELECT 1 FROM json_tree({column}) WHERE type = 'text'"
        # A tool call is stored as [id, name, arguments]; SQLite writes its path `$.tool_calls[0]`
        # or `$."tool_calls"[0]`, by version.
        f" AND value {_LIKE} AND NOT (key = 0 AND instr(path, 'tool_calls') > 0))"
    )
    return (
        _confirmed(found, f"{_ANSWER_HOLDS}({column}, ?)"),
        [*([loose] * (2 if whole else 1)), words],
    )


def _confirmed(found: str, confirm: str) -> str:
    """`confirm` asked only of a row `found` holds: SQLite orders the terms of an AND as it likes,
    and would run Python on every row before a costlier subquery, but keeps a CASE's order."""
    return f"(CASE WHEN {found} THEN {confirm} ELSE 0 END)"


def _loose(words: str) -> str:
    """A LIKE pattern every stored form of `words` matches: each ASCII character JSON writes as
    itself kept (% and _ meaning themselves), anything else (a letter beyond ASCII, a quote, a
    backslash) any text, since JSON may have escaped it."""
    parts = ["%"]
    for character in words:
        if " " <= character <= "~" and character not in '"\\':
            parts.append(f"\\{character}" if character in "%_" else character)
        elif parts[-1] != "%":
            parts.append("%")
    if parts[-1] != "%":
        parts.append("%")
    return "".join(parts)


@functools.lru_cache(maxsize=8)
def _forms(words: str) -> tuple[str, ...]:
    """`words` lower-cased as written and as JSON writes them inside a string."""
    escaped = json.dumps(words, ensure_ascii=False)[1:-1]
    return tuple(dict.fromkeys((words.lower(), escaped.lower())))


def _text_holds(text: object, words: str) -> bool:
    if not isinstance(text, str):
        return False
    held = _unescaped(text).lower()
    return any(form in held for form in _forms(words))


def _unescaped(text: str) -> str:
    """`text` with each `\\uXXXX` JSON escape written as its letter, so JSON stored with
    `ensure_ascii` reads as JSON stored without it."""
    if "\\u" not in text:
        return text
    units = _ESCAPED_UNIT.sub(lambda unit: chr(int(unit[1], 16)), text)
    # A letter beyond the first plane is escaped as two halves, joined again here.
    return units.encode("utf-16", "surrogatepass").decode("utf-16", "replace")


def _answer_holds(output: object, words: str) -> bool:
    """Whether the values `traces` reads back from a call's output hold the words."""
    try:
        read: object = json.loads(output) if isinstance(output, str) else None
    except ValueError:
        return False
    if not isinstance(read, dict):
        return False
    answered = cast(dict[str, Any], read)
    calls: list[Any] = answered.get("tool_calls") or []
    values: list[object] = [
        answered.get("text"),
        *(answered.get("reasoning") or []),
        # Each call is [id, name, arguments]; its id is no one's words.
        *(part for call in calls if isinstance(call, list) for part in cast(list[Any], call)[1:3]),
    ]
    return any(_text_holds(value, words) for value in values)
