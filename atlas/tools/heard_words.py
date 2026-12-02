"""What a heard save quotes (docs/adr/2026-10-30-who-may-change-memory.md): the other person's own
words, which UpdateMemory's `words` names and code finds in what the run read of their
message. That is a value of a source read Atlas carried into the run (the email or thread as the
change's first look and fresh read hold it) or a tool's result. Atlas's own account of the change
(what changed, its account and ids) is prose around those values and is never a quote; nor is a
single token, which is an id or an address rather than words. Only words in what Atlas carried in
are the sender's (`carried_in`): a tool's result may hold anyone's, a web page's or the user's
own."""

import json
import sqlite3
from collections.abc import Collection, Iterator
from typing import cast

from atlas.memory.handover import own_words_hold

_DECODER = json.JSONDecoder()


def read_by_the_run(database: sqlite3.Connection, session_ids: Collection[str], words: str) -> bool:
    """Whether `words` are someone else's that the run of `session_ids` read: in a value of a
    source read carried into it or in a tool's result, case, spacing and curly quote marks
    aside, and at least two words."""
    if sum(any(c.isalpha() for c in token) for token in words.split()) < 2:
        return False
    return any(own_words_hold(words, read) for read in _what_was_read(database, session_ids))


def carried_in(
    database: sqlite3.Connection, session_id: str | None, message_id: str | None, words: str
) -> bool:
    """Whether `words` are in what Atlas carried into the work that began with message
    `message_id` of `session_id`: a value of that message, or of a fresh read of its source Atlas
    put after it, never a tool's result."""
    if session_id is None or message_id is None or not message_id.isdigit():
        return False
    rows = database.execute(
        "SELECT content,api_content FROM messages WHERE session_id=? AND role='user' AND summary=0"
        " AND (id=? OR id>? AND json_extract(display_metadata,'$.from_atlas'))",
        (session_id, int(message_id), int(message_id)),
    )
    return any(
        own_words_hold(words, value)
        for content, api_content in rows
        for text in {str(content or ""), str(api_content or "")}
        for value in _values_in(text)
    )


def read_in_a_mac_file(
    database: sqlite3.Connection, session_ids: Collection[str], words: str
) -> bool:
    """Whether `words` are in a file the run read on the user's Mac (`Read` with a machineId): the
    user's own files, which nobody else said to Atlas."""
    marks = ",".join("?" * len(session_ids))
    rows = database.execute(
        "SELECT content FROM messages"
        f" WHERE session_id IN ({marks}) AND role='tool' AND tool_name='Read' AND summary=0",
        tuple(session_ids),
    )
    for (content,) in rows:
        try:
            read: object = json.loads(str(content or ""))
        except ValueError:
            continue
        if not isinstance(read, dict):
            continue
        found = cast(dict[str, object], read)
        if "machineId" in found and any(
            own_words_hold(words, value) for value in _strings(found.get("content"))
        ):
            return True
    return False


def _what_was_read(database: sqlite3.Connection, session_ids: Collection[str]) -> Iterator[str]:
    """Every text the run read from outside: a tool's result whole, and each string value of the
    JSON in a tool's result or a message Atlas carried in. A summary of earlier turns is a
    summariser's words, never read."""
    marks = ",".join("?" * len(session_ids))
    rows = database.execute(
        "SELECT role,content,api_content FROM messages"
        f" WHERE session_id IN ({marks}) AND role IN ('user','tool') AND summary=0",
        tuple(session_ids),
    )
    for role, content, api_content in rows:
        for text in {str(content or ""), str(api_content or "")}:
            if role == "tool":
                yield text
            yield from _values_in(text)


def _values_in(text: str) -> Iterator[str]:
    """The string values of each JSON object or array in `text`, decoded."""
    at = 0
    while (start := _next_json(text, at)) is not None:
        try:
            value, end = _DECODER.raw_decode(text, start)
        except ValueError:
            at = start + 1
            continue
        yield from _strings(value)
        at = end


def _next_json(text: str, at: int) -> int | None:
    found = [index for index in (text.find("{", at), text.find("[", at)) if index >= 0]
    return min(found) if found else None


def _strings(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for each in cast(dict[str, object], value).values():
            yield from _strings(each)
    elif isinstance(value, list):
        for each in cast(list[object], value):
            yield from _strings(each)
