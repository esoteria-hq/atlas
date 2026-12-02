"""How a tool's write reads on its approval card (`tool.action`), declared beside the tool
(`registry.register(..., card=...)`): the app it acts in, a plain heading, labelled lines (before
→ after where it changes something) and its yes word. `drawn` reads them from the exact call
stored on the card, so the card shows exactly the action that runs on its yes; a line whose value
the call doesn't hold is left out. A raw Google or Microsoft request keeps the raw request card
(`RAW_REQUESTS`). Apps whose actions come from a catalogue (the apps table, Instantly) share one
description (`catalogue_card`): the action's own name as words, its arguments' names as labels,
and its verb as the yes."""

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, cast

from atlas.store.card_headings import action_words

type JsonObject = dict[str, Any]

# Calls whose card is the raw request itself, with Run as its yes: each provider's method caller,
# with the provider whose catalogue holds its methods.
RAW_REQUESTS: Mapping[str, str] = {"RunGoogleMethod": "google", "RunMicrosoftMethod": "microsoft"}
# The yes of a write whose tool no longer says how its card reads (a card older than its tool).
APPLY = "Apply"


@dataclass(frozen=True)
class Call:
    """A write exactly as stored on its card: its arguments, what the engine saw of its target
    (a page's element, a campaign's resolved draft), {} when nothing, and the names the work read
    the ids it names by (`store.read_names`), which its lines and heading say in their place.
    `apps` is each of the user's connections' app as the user knows it, by the connection's id
    (`Connection.app_name`), for a call that names its connection only by id."""

    arguments: JsonObject
    target: JsonObject
    names: Mapping[str, str] = field(default_factory=dict[str, str])
    apps: Mapping[str, str] = field(default_factory=dict[str, str])


@dataclass(frozen=True)
class Line:
    """One labelled line. Its value is `at` a dotted path in the call's arguments ("fields.title"),
    or in its target when the path starts "target."; a tuple of keys for a key holding a dot.
    `was` is where the value it replaces is, on a line that changes something (before → after);
    `shown` reads a value that isn't words, None leaving the line out."""

    label: str
    at: str | tuple[str, ...]
    was: str | None = None
    shown: Callable[[object], str | None] | None = None


@dataclass(frozen=True)
class ActionCard:
    """How one write's card reads. `heading` names values as {path}, or {path|words} for the words
    said when the call holds none, or only an id the rep can't read ("Comment on
    {fields.issueId|a Linear issue}"). `quiet` are the arguments that only say how the call is
    made (a connection's id, a retry's request id); any other argument no line shows still gets
    its own line, so nothing the call does is left off its card. `no` is the word on its no:
    Dismiss, or Deny where the card only allows or refuses this one call."""

    app: str
    heading: str
    yes: str
    lines: tuple[Line, ...] = ()
    quiet: tuple[str, ...] = ()
    no: str = "Dismiss"


@dataclass(frozen=True)
class AppCards:
    """How one app's write cards are made: under its name, with the arguments that only say how
    any of its calls is made (its connection's id, a retry's request id) quiet on each."""

    app: str
    quiet: tuple[str, ...]

    def card(self, heading: str, yes: str, *lines: Line) -> ActionCard:
        return ActionCard(self.app, heading, yes, lines, self.quiet)


# A tool's card: one way it always reads, or one per call (a rename and a move read apart).
type Declared = ActionCard | Callable[[Call], ActionCard]


@dataclass(frozen=True)
class Drawn:
    """A write's card as drawn from its call: each line its label, value and the value it
    replaces (None for a line that changes nothing)."""

    app: str
    heading: str
    yes: str
    lines: list[tuple[str, str, str | None]]
    no: str = "Dismiss"


def drawn(declared: Declared | None, call: Call) -> Drawn:
    """The card `declared` describes, read from `call`; every argument by its name, with Apply,
    for a tool that declares none."""
    if declared is None:
        declared = ActionCard(app="Action", heading="", yes=APPLY, lines=_lines(call.arguments))
    card = declared if isinstance(declared, ActionCard) else declared(call)
    lines: list[tuple[str, str, str | None]] = []
    for line in (*card.lines, *_unshown(card, call)):
        raw = _value(call, line.at)
        value = line.shown(raw) if line.shown else words(raw)
        if value:
            lines.append((line.label, value, words(_value(call, line.was)) if line.was else None))
    return Drawn(
        app=card.app, heading=_filled(card.heading, call), yes=card.yes, lines=lines, no=card.no
    )


def _unshown(card: ActionCard, call: Call) -> tuple[Line, ...]:
    """A line for each argument of the call that none of the card's lines shows."""
    shown = {
        _keys(at)
        for at in (*(line.at for line in card.lines), *(line.was for line in card.lines))
        if at is not None and _keys(at)[0] != "target"
    } | {_keys(at) for at in card.quiet}
    return tuple(
        line
        for line in _lines(call.arguments)
        if not any(_keys(line.at)[: len(keys)] == keys for keys in shown)
    )


def _keys(at: str | tuple[str, ...]) -> tuple[str, ...]:
    return tuple(at.split(".")) if isinstance(at, str) else at


def words(value: object) -> str | None:
    """A value as a card line reads it: words as they are, a number, Yes or No, a list of words
    joined; anything else as compact JSON; None for nothing."""
    if value is None or value == "" or value == [] or value == {}:
        return None
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, int | float):
        return str(value)
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, list):
        each = cast(list[object], value)
        if all(isinstance(one, str | int | float) for one in each):
            return ", ".join(str(one) for one in each)
    return json.dumps(value, ensure_ascii=False)


def _value(call: Call, at: str | tuple[str, ...] | None) -> object:
    if at is None:
        return None
    keys = list(_keys(at))
    value: object = call.arguments
    if keys[0] == "target":
        value, keys = call.target, keys[1:]
    for key in keys:
        value = cast(dict[str, object], value).get(key) if isinstance(value, dict) else None
    return named(value, call.names)


def named(value: object, names: Mapping[str, str]) -> object:
    """An id, or each of a list of them, as the name it was read by; anything else as it is."""
    if isinstance(value, str | int) and not isinstance(value, bool) and str(value) in names:
        return names[str(value)]
    if isinstance(value, list):
        return [named(one, names) for one in cast(list[object], value)]
    return value


_PLACE = re.compile(r"\{([^{}|]+)(?:\|([^{}]*))?\}")
# A token the rep can't read as a name: long, with a digit, no spaces or punctuation (a UUID, a
# Notion page's id, a Figma file's key).
AN_ID = re.compile(r"(?=.*\d)[A-Za-z0-9_-]{16,}")


def _filled(heading: str, call: Call) -> str:
    def filled(found: re.Match[str]) -> str:
        value = words(_value(call, found[1]))
        if value is None or "\n" in value or AN_ID.fullmatch(value):
            return found[2] or ""
        return value

    return " ".join(_PLACE.sub(filled, heading).split())


# Verbs an app's action names start with (or end with, named noun first: "lead_delete"), and the
# plain word for an API's own ("upsert" saves).
_VERBS = frozenset(
    {
        *("activate", "add", "append", "archive", "assign", "attach", "book", "cancel", "change"),
        *("close", "comment", "complete", "copy", "create", "deactivate", "delete", "duplicate"),
        *("edit", "enroll", "import", "invite", "label", "link", "log", "make", "mark", "merge"),
        *("move", "patch", "pause", "post", "publish", "put", "remove", "rename", "reply"),
        *("reschedule", "restore", "resume", "run", "save", "schedule", "send", "set", "share"),
        *("start", "stop", "submit", "subscribe", "tag", "trigger", "unassign", "unsubscribe"),
        *("update", "upload", "upsert", "verify", "write"),
    }
)
_PLAIN_VERB = {"upsert": "save", "patch": "update", "put": "update"}


def catalogue_card(
    app: str,
    action: str,
    arguments: JsonObject,
    at: str = "",
    quiet: tuple[str, ...] = (),
    described: str = "",
) -> ActionCard:
    """The shared card of an action from an app's catalogue: "Update record in Attio" with
    Update record as its yes, and each of `arguments` (found `at` that path of the call) labelled
    by its name as words; `quiet` as `ActionCard`'s. An action whose name has no verb runs: "Run
    lookup in Hunter". An action named by its API path reads as the app's own description of it
    says, `described` (`_by_description`)."""
    lines = _lines(arguments, _keys(at) if at else ())
    if _API_PATH.search(action):
        heading, yes = _by_description(app, action, described)
        return ActionCard(app=app, heading=heading, yes=yes, lines=lines, quiet=quiet)
    named = action_words(action).split() or ["action"]
    if named[0] in _VERBS:
        verb, rest = named[0], named[1:]
    elif named[-1] in _VERBS:
        verb, rest = named[-1], named[:-1]
    else:
        verb, rest = "run", named
    verb = _PLAIN_VERB.get(verb, verb)
    return ActionCard(
        app=app,
        heading=f"{' '.join([verb, *rest]).capitalize()} in {app}",
        yes=" ".join([verb, *rest[:1]]).capitalize(),
        lines=lines,
        quiet=quiet,
    )


# An action named by its API path, which never reads as words: HubSpot's
# "crm_contacts__post-/crm/objects/2026-09/contacts_/crm/objects/2026-09-beta/{objectType}".
_API_PATH = re.compile(r"[/{}]")
# A description that is a path itself (a few of HubSpot's are), or holds one.
_A_PATH_IN_WORDS = re.compile(r"(?:^|\s)/|[{}]")
# Where a description's first clause ends: "Read a batch of objects by internal ID, or …".
_CLAUSE_END = re.compile(r"[.,;:(]\s|[.;:]$|\s\(")
# The first word of an action's name that names no kind of record ("crm_associations__…").
_ANY_RECORD = frozenset({"crm", "associations", "objects", "object", "schema", "records"})


def _by_description(app: str, action: str, described: str) -> tuple[str, str]:
    """The heading and yes of an action named by its API path, from what its app says it does:
    "Create a contact in HubSpot" with Create as its yes. A description of its verb alone names
    the kind of record the action's name starts with ("Create" on HubSpot's crm_deals reads
    "Create a deal"); with no description that reads, it makes changes."""
    said = _CLAUSE_END.split(" ".join(described.split()), maxsplit=1)[0].strip()
    if not said or _A_PATH_IN_WORDS.search(said):
        return f"Make changes in {app}", "Allow"
    first, *rest = said.split()
    # "Create Association" is "Create association"; a name in capitals ("GDPR") keeps them.
    rest = [word.lower() if word[:1].isupper() and word[1:].islower() else word for word in rest]
    if not rest:
        rest = [_record_of(action)]
    # One thing named alone takes its article: "an association", "a user" (a u most often sounds
    # as "you"); "objects" stays as it is.
    one = rest[0] if len(rest) == 1 else ""
    if first.lower() in _VERBS and one.isalpha() and one.islower() and not one.endswith("s"):
        rest = ["an" if one[0] in "aeio" else "a", one]
    lead = first if first.isupper() else first.capitalize()
    heading = " ".join([lead, *rest])
    if app.casefold() not in heading.casefold():
        heading = f"{heading} in {app}"
    # Its verb is its yes ("Create"); a description that leads with anything else ("Batch",
    # "Permanently") allows.
    return heading, lead if first.lower() in _VERBS else "Allow"


def _record_of(action: str) -> str:
    """The kind of record an action's name starts with, singular: "crm_deals__post-/…" is a
    deal; one that names none, a record."""
    start = re.split(r"__|[-/]", action, maxsplit=1)[0]
    named = [word for word in action_words(start).split() if word not in _ANY_RECORD]
    if not named or not named[-1].isalpha():
        return "record"
    word = named[-1]
    if word.endswith("ies") and word != "series":
        return word[:-3] + "y"
    if word.endswith(("xes", "ches", "shes")):
        return word[:-2]
    return word[:-1] if word.endswith("s") and not word.endswith(("ss", "series")) else word


# Keys that only wrap an action's real fields, as many APIs nest them ({"values": {...}}).
_WRAPPERS = frozenset(
    {
        *("values", "data", "properties", "fields", "attributes", "record", "body", "input"),
        *("params", "parameters"),
    }
)


def _lines(arguments: JsonObject, root: tuple[str, ...] = ()) -> tuple[Line, ...]:
    """A line for each of `arguments` (found at `root` in the call), labelled by its name as
    words, an object's fields one by one, named with the object they are in unless it only
    wraps them; an argument the engine set itself (named with a leading _) is never one."""
    return tuple(
        Line(action_words(label).capitalize(), (*root, *keys)) for label, keys in _paths(arguments)
    )


def _paths(arguments: JsonObject, within: str = "") -> list[tuple[str, tuple[str, ...]]]:
    found: list[tuple[str, tuple[str, ...]]] = []
    for name, value in arguments.items():
        if name.startswith("_"):
            continue
        named = name if name in _WRAPPERS else f"{within} {name}".strip()
        if isinstance(value, dict) and value:
            inner = _paths(cast(JsonObject, value), "" if name in _WRAPPERS else named)
            found += [(label, (name, *keys)) for label, keys in inner]
        else:
            found.append((named, (name,)))
    return found
