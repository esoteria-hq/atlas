"""Compose's generated draft is checked before any text reaches the user or its saved history:
none goes to someone whose Rolodex page is Left out, named in the press or looked up for it."""

import json
import re
import sqlite3
from collections import Counter
from dataclasses import dataclass
from typing import Any, cast

from atlas.memory.addressing import as_you
from atlas.store import rolodex_pages as pages
from atlas.store.left_out import left_out_pages
from atlas.store.rolodex_page_index import IndexedPage
from atlas.store.rolodex_rules import is_address
from atlas.store.sessions import Message, active_history, user_message
from atlas.tool_names import current_name

# The page tools whose result names the person a press looked up.
_LOOKUPS = frozenset({"SearchRolodex", "ReadRolodexFile"})
_QUESTION = re.compile(
    r"^(what|who|why|when|where|how|summari[sz]e|explain|read|tell me|show me|find|look)\b", re.I
)


@dataclass(frozen=True)
class _Person:
    path: str
    name: str
    # Every other way the user may write them: email addresses and other names.
    also: tuple[str, ...]


def filter_draft(
    database: sqlite3.Connection,
    session_id: str,
    text: str,
    *,
    press_id: int | None = None,
) -> str:
    """Refuse drafts to a Left out recipient identified in this press or its Rolodex lookup.
    Information questions can still discuss them. The user's next press checks current exclusions,
    carrying the earlier recipient only for a revision of that draft."""
    left_out = left_out_pages() if text else []
    if not left_out:
        return text
    stored = active_history(database, session_id)
    history = [entry.message for entry in stored]
    user = max((n for n, m in enumerate(history) if m.role == "user"), default=-1)
    if user == -1:
        return text
    instruction = history[user].content
    context = history[user].api_content or instruction
    people = [_person(page) for page in pages.listed("person")]
    first_names = Counter(p.name.split()[0].casefold() for p in people if p.name)
    directed = {
        person.path
        for person in people
        if any(
            _named(name, instruction, directed=True) for name in _names(person, first_names) if name
        )
    }
    explicit = bool(directed) or re.search(r"\bto\s+[^\s]+@[^\s]+", instruction, re.I) is not None
    if press_id is not None and not explicit:
        original = user_message(database, session_id, press_id)
        if original is not None:
            user = next((n for n, entry in enumerate(stored) if entry.id == press_id), user)
            instruction = original.content
            context += "\n" + (original.api_content or original.content)
    question = _information_question(instruction)
    revision = (
        re.match(
            r"^(make|revise|rewrite|change|shorter|longer|warmer|more|less)\b",
            instruction.strip(),
            re.I,
        )
        is not None
    )
    start = user
    if revision and not explicit:
        for earlier in range(user - 1, -1, -1):
            if history[earlier].role != "user":
                continue
            start = earlier
            context += "\n" + (history[start].api_content or history[start].content)
            if (
                re.match(
                    r"^(make|revise|rewrite|change|shorter|longer|warmer|more|less)\b",
                    history[start].content.strip(),
                    re.I,
                )
                is None
            ):
                break
    looked_up_paths = _looked_up(history[start + 1 :])
    by_path = {person.path: person for person in people}
    for held in left_out:
        person = by_path.get(held.path)
        if person is None:
            continue
        addressed = _greeted(person, text, first_names)
        mentioned = (
            person.path in directed
            if explicit
            else any(_named(name, context) for name in _names(person, first_names) if name)
        )
        looked_up = person.path in looked_up_paths and not explicit
        if not addressed and (question or not (mentioned or looked_up)):
            continue
        # The page keeps why about "the user" ("the user said not to email him"), said to them
        # as a sentence of its own.
        said = as_you(held.why, on_a_page=True).rstrip(".") if held.why else ""
        why = f" {said[:1].upper()}{said[1:]}." if said else ""
        refused = f"{held.name} is left out of every draft.{why} Atlas won't draft to them."
        # Their own asking not to be written to is the one leave-out the user can't lift.
        if held.by != "them":
            first = held.name.split()[0]
            refused += f" You can change it by telling Atlas to write to {first} again."
        return refused
    return text


def _person(page: IndexedPage) -> _Person:
    handles = cast("list[object]", page.top.get("handles") or [])
    others = cast("list[object]", page.top.get("other_names") or [])
    emails = [str(h).strip().lower() for h in handles if is_address(str(h))]
    return _Person(page.path, page.name, (*emails, *(str(o) for o in others)))


def _names(person: _Person, first_names: Counter[str]) -> list[str]:
    names = [person.path, person.path.removesuffix(".md"), *person.also, person.name]
    if person.name and first_names[person.name.split()[0].casefold()] == 1:
        names.append(person.name.split()[0])
    return names


def _named(name: str, text: str, *, directed: bool = False) -> bool:
    prefix = r"\b(?:to|for)\s+" if directed else r"(?<![\w@])"
    return re.search(prefix + re.escape(name) + r"(?![\w@])", text, re.I) is not None


def _greeted(person: _Person, text: str, first_names: Counter[str]) -> bool:
    names = [person.name]
    if person.name and first_names[person.name.split()[0].casefold()] == 1:
        names.append(person.name.split()[0])
    return any(
        re.match(r"^\s*(hi|hello|dear|hey)\s+" + re.escape(name) + r"\b", text, re.I)
        for name in names
        if name
    )


def _looked_up(history: list[Message]) -> set[str]:
    """The person pages the press's lookups landed on: a search finding one page, a page read."""
    paths = set[str]()
    for message in history:
        if message.role != "tool" or current_name(message.tool_name or "") not in _LOOKUPS:
            continue
        try:
            result = json.loads(message.content)
        except (ValueError, TypeError):
            continue
        if not isinstance(result, dict):
            continue
        result = cast(dict[str, Any], result)
        found = result.get("pages", [result])
        if isinstance(found, list) and len(cast(list[Any], found)) == 1:
            item = cast(list[Any], found)[0]
            path = cast(dict[str, Any], item).get("path") if isinstance(item, dict) else None
            if isinstance(path, str) and path.startswith("people/"):
                paths.add(path)
    return paths


def _information_question(instruction: str) -> bool:
    return (
        _QUESTION.match(instruction.strip()) is not None
        and re.search(
            r"\b(reply|respond|draft|write|send|say to|tell them)\b",
            instruction,
            re.I,
        )
        is None
    )
