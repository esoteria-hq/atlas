"""A Canvas's live sources, as its leading `atlas-canvas-sources` block declares them, the way Grok
Bot's canvas declares its own (`cursor-canvas-sources`): each source an id with a `kind` and a
`snapshot`. A "connector" source names one of Atlas's tools that reads through one of the user's
connections and its arguments, which the engine runs when the Canvas opens and on its Refresh; a
"routine" source is a slot a routine fills with `canvas_set_data`, every value keeping its
snapshot's shape (docs/adr/2026-11-02-live-canvas-sources-only-read.md)."""

import json
import re
from dataclasses import dataclass
from typing import Literal, cast

from atlas.tools.registry import (
    Account,
    AsItRuns,
    effects,
    makes_file,
    needs_of,
    registered_names,
    row_of,
    spends_credits,
    tool_configured,
)
from atlas.tools.tool_effects import changes_something

type Kind = Literal["connector", "routine"]
type Json = None | bool | int | float | str | list["Json"] | dict[str, "Json"]

PRAGMA = "atlas-canvas-sources"
MOST_SOURCES = 8
MOST_VALUE_BYTES = 64 * 1024
MOST_ARGUMENT_BYTES = 8 * 1024
_ID = re.compile(r"^[a-z][A-Za-z0-9_]{0,63}$")
_BLOCK = re.compile(r"^﻿?\s*/\*\s*" + PRAGMA + r"[^\S\n]*\n(.*?)\*/", re.DOTALL)


@dataclass(frozen=True)
class Source:
    id: str
    kind: Kind
    snapshot: Json
    tool: str | None = None
    arguments: dict[str, Json] | None = None


class Refused(ValueError):
    """The sources block breaks a rule; the message says which, in words for the model."""


def declared(source: str) -> list[Source]:
    """The sources `source`'s leading block declares, in its order; none without a block.
    Raises `Refused` for a block that breaks a rule."""
    found = _BLOCK.match(source)
    if found is None:
        if PRAGMA in source[:2000]:
            raise Refused(
                f"The {PRAGMA} block must open the file: /* {PRAGMA} then a new line, its JSON, "
                "then */."
            )
        return []
    try:
        block: object = json.loads(found.group(1))
    except ValueError as error:
        raise Refused(f"The {PRAGMA} block isn't JSON: {error}.") from error
    if not isinstance(block, dict):
        raise Refused(f"The {PRAGMA} block is a JSON object of sources by id.")
    entries = cast(dict[str, object], block)
    if len(entries) > MOST_SOURCES:
        raise Refused(f"A Canvas declares at most {MOST_SOURCES} sources.")
    return [_source(name, entry) for name, entry in entries.items()]


def _source(name: str, entry: object) -> Source:
    if not _ID.fullmatch(name):
        raise Refused(
            f'Source id "{name}" must start with a small letter, then letters, digits or _.'
        )
    if not isinstance(entry, dict):
        raise Refused(f'Source "{name}" is an object with its kind and snapshot.')
    said = cast(dict[str, object], entry)
    kind = said.get("kind")
    if kind not in ("connector", "routine"):
        raise Refused(f'Source "{name}" has kind "connector" or "routine".')
    if "snapshot" not in said:
        raise Refused(f'Source "{name}" needs a snapshot: its value until one comes.')
    snapshot = cast(Json, said["snapshot"])
    if size(snapshot) > MOST_VALUE_BYTES:
        raise Refused(f'Source "{name}"\'s snapshot is over 64 KB.')
    if kind == "routine":
        return Source(name, "routine", snapshot)
    tool = said.get("tool")
    if not isinstance(tool, str) or not live_read(tool):
        raise Refused(
            f'Source "{name}" names a tool that only reads through one of the user\'s '
            "connections, as tool_search lists it; a tool that changes something can't be a "
            "source."
        )
    arguments = said.get("arguments", {})
    if not isinstance(arguments, dict):
        raise Refused(f'Source "{name}"\'s arguments are a JSON object.')
    if size(cast(Json, arguments)) > MOST_ARGUMENT_BYTES:
        raise Refused(f'Source "{name}"\'s arguments are over 8 KB.')
    return Source(name, "connector", snapshot, tool, cast(dict[str, Json], arguments))


def live_read(tool: str) -> bool:
    """Whether `tool` may feed a Canvas: one of Atlas's tools, configured here, that works through
    one of the user's connections and is a read on its Connectors page (`registry.row_of`), changes
    nothing (`tool_effects.changes_something`), makes or saves nothing (`Effects.acts`: that page
    counts a private draft as a read), isn't checked as it runs for what it does on a page
    (`AsItRuns`: `sign_in_code` types a code), and, as it was registered, spends no
    credits and makes no file per call (`registry.spends_credits`, `registry.makes_file`): a
    Canvas would spend them, or leave one, each time it opens."""
    action = row_of(tool)
    return (
        tool in registered_names()
        and tool_configured(tool)
        and isinstance(needs_of(tool), Account)
        and action is not None
        and action[1] == "reads"
        and not changes_something(tool)
        and effects(tool).acts is False
        and not isinstance(effects(tool).auto_review, AsItRuns)
        and not spends_credits(tool)
        and not makes_file(tool)
    )


def declaration(source: Source) -> str:
    """What `source` is declared to be, as one string: a kept value counts only while the
    Canvas's newest version declares the source the same way (its kind, tool, arguments and
    snapshot); a version that changes it draws the new snapshot until it is read or set again."""
    return json.dumps(
        [source.kind, source.tool, source.arguments, source.snapshot],
        ensure_ascii=False,
        sort_keys=True,
    )


def size(value: Json) -> int:
    """`value`'s size as JSON, in bytes."""
    return len(json.dumps(value, ensure_ascii=False).encode())


def same_shape(value: Json, snapshot: Json) -> bool:
    """Whether `value` keeps `snapshot`'s shape: the same JSON kind at the top, and every key the
    snapshot has present with the same kind of value, all the way down (a list's items checked
    against its first item); a value may carry more keys."""
    if isinstance(snapshot, bool) or isinstance(value, bool):
        return isinstance(snapshot, bool) and isinstance(value, bool)
    if isinstance(snapshot, (int, float)):
        return isinstance(value, (int, float))
    if isinstance(snapshot, str):
        return isinstance(value, str)
    if snapshot is None:
        return value is None
    if isinstance(snapshot, list):
        if not isinstance(value, list):
            return False
        return not snapshot or all(same_shape(item, snapshot[0]) for item in value)
    if not isinstance(value, dict):
        return False
    return all(key in value and same_shape(value[key], kept) for key, kept in snapshot.items())
