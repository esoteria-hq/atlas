"""A send on a website waits for the user's yes
(docs/adr/2026-10-10-a-browser-send-is-parked-until-the-rep-approves.md).
"""

import json
import re
from dataclasses import dataclass
from typing import cast

from cloud_computer.browser_errors import MustPropose
from cloud_computer.page_scripts import called, method

# Which labels count as a send, and why: this file's ADR, Since (2026-10-29).
_SEND_WORDS = (
    "send",
    "submit",
    "post",
    "publish",
    "reply",
    "pay",
    "buy",
    "purchase",
    "order",
    "checkout",
    "confirm",
    "reserve",
    "subscribe",
    "connect",
    "invite",
    "apply",
    "accept",
    "delete",
    "unsubscribe",
    "upgrade",
    "downgrade",
    "rsvp",
)
_SCHEDULED = (
    "ride",
    "pickup",
    "pick-up",
    "delivery",
    "appointment",
    "demo",
    "call",
    "visit",
    "tour",
    "consultation",
)
_SEND_COMMANDS = (
    "book",
    "request",
    "register",
    rf"schedule(\s*$|\s+(a\s+|an\s+|my\s+|your\s+|the\s+)?({'|'.join(_SCHEDULED)})s?)",
)
_SEND_PHRASES = (
    r"check out(\s+(now|securely))?\s*$",
    r"complete\s+(my\s+|your\s+)?(booking|reservation|order|purchase|payment)",
    r"start\s+(my\s+|your\s+|a\s+)?(free\s+)?(subscription|membership|trial)",
    r"(cancel|end)\s+(\S+\s+){0,2}?(subscriptions?|memberships?|plan|trial|renewal|orders?"
    r"|items?|booking|reservation|appointment)\b",
    r"(finish|complete)\s+(my\s+|the\s+)?cancellation",
    r"turn\s+off\s+auto-?\s*renew",
    r"(change|switch)\s+(my\s+|your\s+)?plan\b",
    r"get\s+(my\s+|your\s+)?tickets?\b",
    r"wait[\s-]?list\b",
    r"notify\s+me\b",
    r"(continue|proceed)\b[^\n]*[$€£¥₹]\s?\d",
)
_SENDS = re.compile(
    "|".join(
        [
            rf"\b({'|'.join(_SEND_WORDS)})\b",
            rf"^\s*({'|'.join(_SEND_COMMANDS)})\b",
            *(rf"\b{phrase}" for phrase in _SEND_PHRASES),
        ]
    ),
    re.IGNORECASE | re.MULTILINE,
)

# The key names browser-use's SendKeysEvent presses as Enter (its aliases), and the keypad's.
_ENTER_KEYS = frozenset({"enter", "return", "numpadenter"})
_SPACE_KEYS = frozenset({"space", "spacebar"})

_UNSEEN = (
    "The focused field sits in a frame from another site, where Atlas can't see what that key "
    "would press: click the send button in it by its number instead, or propose it with "
    "ProposeElementClick, so the user approves it first."
)

_IN_PAGE = ("parking.js",)
MARK_BUTTON = method("markButton", *_IN_PAGE)
LABELS = method("labels", *_IN_PAGE)
PRESSES = method("presses", *_IN_PAGE)
MARK_PRESSED = method("markPressed", *_IN_PAGE)
FIND = called("findAnywhere", *_IN_PAGE)
RECORD_FIELDS = called("recordFields", *_IN_PAGE)
PUT_WORDS = called("putWords", *_IN_PAGE)
PUT_TYPED = method("putTyped", *_IN_PAGE)
READ_TOTAL = called("readTotal", *_IN_PAGE)
READ_FIELDS = called("readFields", *_IN_PAGE)


def sends(label: str) -> bool:
    """Whether a button reading `label` would send, post, pay or change something for others."""
    return _SENDS.search(label) is not None


def pressed_key(keys: str) -> str:
    """What pressing `keys` presses on the focused element, read as browser-use's SendKeysEvent
    reads them: "enter", "space" or "other"."""
    main = keys.rsplit("+", 1)[-1].strip().lower() if keys != "+" else "+"
    if "\n" in keys or "\r" in keys or main in _ENTER_KEYS:
        return "enter"
    if " " in keys or main in _SPACE_KEYS:
        return "space"
    return "other"


def typed_key(text: str) -> str:
    """What typing `text` key by key presses, as `pressed_key` answers: browser-use types a line
    break as Enter."""
    if "\n" in text or "\r" in text:
        return "enter"
    return "space" if " " in text else "other"


def labels_in(found: str) -> list[str]:
    return [str(each) for each in cast(list[object], json.loads(found))]


def pressed_send(found: str) -> tuple[int, str] | None:
    """Of the controls `PRESSES` found an input presses, the first that reads as sending
    (`sends`): its place among them and what it says; None when none does. Raises MustPropose
    when `PRESSES` couldn't see them (focus in a frame from another site)."""
    pressed = cast(list[list[object]] | None, json.loads(found))
    if pressed is None:
        raise MustPropose(_UNSEEN)
    for index, says in enumerate(pressed):
        for each in says:
            if sends(str(each)):
                return index, str(each)
    return None


def refuse_send(found: str, doing: str) -> None:
    """Refuse `doing` (as "Clicking", "Pressing Enter") when a control it presses, as `PRESSES`
    found them, reads as sending: the user approves a website send on its card first."""
    pressed = pressed_send(found)
    if pressed is not None:
        raise MustPropose(
            f"{doing} would press {pressed[1]}, which sends or changes something for someone "
            "else: propose it with ProposeElementClick, so the user approves it first."
        )


@dataclass
class Field:
    label: str
    value: str
    marker: str
    one_line: bool = False


@dataclass
class ParkedPage:
    parked_id: str
    target_id: str
    url: str
    title: str
    button: str
    fields: list[Field]
    parked_at: float
    total: str = ""


def recorded_fields(found: str) -> list[Field]:
    return [Field(**each) for each in json.loads(found)]


class Reloaded(Exception):
    """The parked page lost its marks: it reloaded or went elsewhere."""


def what_changed(page: ParkedPage, found: str) -> str | None:
    """How the page no longer matches the card, in words: its button or its total line saying
    something else ("the button no longer says what the card shows"), or the first parked field
    that differs ("Message no longer says what the card shows"); None when all still match.
    Raises Reloaded when the button's mark is gone."""
    now = json.loads(found)
    if not now["button"]:
        raise Reloaded
    if _words(now["says"]) != _words(page.button):
        return "the button no longer says what the card shows"
    if page.total and _words(now["total"]) != _words(page.total):
        return "the total no longer says what the card shows"
    values = {each["marker"]: each["value"] for each in now["fields"]}
    for each in page.fields:
        if each.marker not in values:
            return f"{each.label} isn't on it any more"
        if values[each.marker] != each.value:
            return f"{each.label} no longer says what the card shows"
    return None


def _words(said: str) -> str:
    return " ".join(said.split())
