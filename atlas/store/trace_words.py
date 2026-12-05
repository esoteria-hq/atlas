"""Whether a Trace holds an Admin's words (`atlas trace list --grep`), case-insensitively."""

import functools
import json
import re
import sqlite3
from typing import Any, cast

_TEXT_HOLDS = "trace_text_holds"
_ANSWER_HOLDS = "trace_answer_holds"
_ESCAPED_UNIT = re.compile(r"\\u([0-9a-fA-F]{4})")


def register(database: sqlite3.Connection) -> None:
    """Make the connection able to run `text_holding` and `answer_holding`; again is harmless."""
    database.create_function(_TEXT_HOLDS, 2, _text_holds, deterministic=True)
    database.create_function(_ANSWER_HOLDS, 2, _answer_holds, deterministic=True)


_LIKE = "LIKE ? ESCAPE '\\'"
_OUTPUT_KEYS = json.dumps(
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
    the values it binds."""
    loose = _loose(words)
    whole = "" if _in_every_outputs_keys(words) else f"{column} {_LIKE} AND "
    found = (
        f"{whole}EXISTS (SELECT 1 FROM json_tree({column}) WHERE type = 'text'"
        # SQLite writes a tool call's path `$.tool_calls[0]` or `$."tool_calls"[0]`, by version.
        f" AND value {_LIKE} AND NOT (key = 0 AND instr(path, 'tool_calls') > 0))"
    )
    return (
        _confirmed(found, f"{_ANSWER_HOLDS}({column}, ?)"),
        [*([loose] * (2 if whole else 1)), words],
    )


def _in_every_outputs_keys(words: str) -> bool:
    """Whether every stored output holds `words` in its keys, so matching the output whole tells
    no call from another."""
    return words.lower() in _OUTPUT_KEYS


def _confirmed(found: str, confirm: str) -> str:
    """SQLite orders an AND's terms as it likes but keeps a CASE's order, so `confirm` runs only
    on a row `found` holds."""
    return f"(CASE WHEN {found} THEN {confirm} ELSE 0 END)"


def _loose(words: str) -> str:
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
    escaped = json.dumps(words, ensure_ascii=False)[1:-1]
    return tuple(dict.fromkeys((words.lower(), escaped.lower())))


def _text_holds(text: object, words: str) -> bool:
    if not isinstance(text, str):
        return False
    held = _unescaped(text).lower()
    return any(form in held for form in _forms(words))


def _unescaped(text: str) -> str:
    if "\\u" not in text:
        return text
    units = _ESCAPED_UNIT.sub(lambda unit: chr(int(unit[1], 16)), text)
    # A letter beyond the first plane is escaped as two halves, joined again here.
    return units.encode("utf-16", "surrogatepass").decode("utf-16", "replace")


def _answer_holds(output: object, words: str) -> bool:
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
        *(part for call in calls if isinstance(call, list) for part in cast(list[Any], call)[1:3]),
    ]
    return any(_text_holds(value, words) for value in values)
