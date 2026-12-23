"""Resolve explicit named accessibility control requests against a native window."""

import re
from dataclasses import dataclass
from typing import Literal

from atlas.store.sessions import JsonObject

_LABEL = r"([\w][\w '’-]{0,56}?)"
_REQUEST = re.compile(
    r"(?:(?:can|could|would) you )?(?:please )?"
    r"(check|uncheck|clear|select|turn on|turn off|click(?: on)?|press|toggle) (?:the )?"
    + _LABEL
    + r" (check ?box|radio button|switch|button)"
    r"(?: in " + _LABEL + r")?"
    r"(?: and confirm(?: that)? it is (checked|unchecked|on|off|selected))?[.?!]?",
    re.I,
)
_PRIVATE = re.compile(
    r"\b(?:sign.in|log.in|signin|login|password|credentials?|security|administrator|"
    r"private|incognito|permissions?|privacy|billing|authenticat\w*|banking)\b",
    re.I,
)
_SENSITIVE = re.compile(
    r"\b(?:accept|allow|consent|grant|approve|agree|authorize|pay|order|payment|"
    r"buy|purchase|subscribe|unsubscribe|confirm|cancel|delete|erase|send|post|"
    r"revoke|reset|admin|access|terms|remove|unlock|share|upload|install|submit|"
    r"transfer|trust|publish|export|overwrite|save|sign|and|then|if|or|unless)\b",
    re.I,
)


type Role = Literal["AXButton", "AXSwitch", "AXCheckBox", "AXRadioButton"]
_ROLES: dict[str, Role] = {
    "checkbox": "AXCheckBox",
    "radiobutton": "AXRadioButton",
    "switch": "AXSwitch",
    "button": "AXButton",
}


@dataclass(frozen=True)
class Control:
    label: str
    role: Role
    desired: int | None
    app: str | None
    confirmation: str | None

    def matches(self, app: str, title: str) -> bool:
        if self.app and self.app.casefold() != app.casefold():
            return False
        # A button does whatever its window is about. A checkbox, switch or radio button changes
        # only itself, so a document called "Terms and conditions" says nothing against it.
        about = f"{title} {self.label}" if self.role == "AXButton" else self.label
        if _PRIVATE.search(f"{app} {title} {self.label}") or _SENSITIVE.search(about):
            return False
        return self.confirmation is None or (
            self.desired is not None and self.confirmation.casefold() == self.word(self.desired)
        )

    def spelling(self, item: JsonObject) -> str:
        """Keep the label's original case, without echoing other screen text."""
        for key in ("title", "description"):
            text = item.get(key)
            if isinstance(text, str) and text.casefold() == self.label.casefold():
                return text
        return self.label

    def word(self, value: int) -> str:
        if self.role == "AXRadioButton":
            return "selected" if value else "unselected"
        if self.role == "AXSwitch":
            return "on" if value else "off"
        return "checked" if value else "unchecked"


def parse(words: str) -> Control | None:
    matched = _REQUEST.fullmatch(" ".join(words.split()))
    if not matched:
        return None
    verb, label, kind, app, confirmation = matched.groups()
    verb = verb.lower().removesuffix(" on") if verb.lower().startswith("click") else verb.lower()
    if verb == "check" and label.lower().startswith("on "):
        return None
    kind = kind.lower().replace(" ", "")
    role = _ROLES[kind]
    allowed = {
        "check": ("checkbox",),
        "uncheck": ("checkbox",),
        "clear": ("checkbox",),
        "turn on": ("switch", "checkbox"),
        "turn off": ("switch", "checkbox"),
        "select": ("radiobutton", "checkbox"),
        "toggle": ("checkbox", "switch"),
    }
    if verb in allowed and kind not in allowed[verb]:
        return None
    desired = {"check": 1, "uncheck": 0, "clear": 0, "select": 1, "turn on": 1, "turn off": 0}.get(
        verb
    )
    if role == "AXRadioButton":
        desired = 1
    return Control(label, role, desired, app, confirmation)


@dataclass(frozen=True)
class Pair:
    first: Control
    second: Control

    def matches(self, app: str, title: str) -> bool:
        return self.first.matches(app, title) and self.second.matches(app, title)


@dataclass(frozen=True)
class Scroll:
    direction: Literal["up", "down"]
    amount: int

    def matches(self, app: str, title: str) -> bool:
        return not _PRIVATE.search(f"{app} {title}")


def scroll(words: str) -> Scroll | None:
    match = re.fullmatch(
        r"(?:please,? )?scroll (up|down)( a little)?(?:,? please)?[.!?]?",
        " ".join(words.casefold().split()),
    )
    if not match:
        return None
    return Scroll("up" if match[1] == "up" else "down", 1 if match[2] else 3)


type Request = Control | Pair | Scroll
_PAIR_HOLD = "I couldn’t verify both instructions. I left the controls alone."
_JOIN = re.compile(r"[,.;]? (and then|then|and) ", re.I)
_KINDS = re.compile(r"\b(?:check ?box|switch|button)\b", re.I)
_EXPLICIT = re.compile(
    r"(?:(?:can|could|would) you )?(?:please )?(?:check|uncheck|clear|turn on|turn off) ", re.I
)


_UNSURE = re.compile(
    r"^(?:(?:(?:can|could|would) you |please |and |an |in |on |then |do not |don['’]t |never ))+",
    re.I,
)


def _asks_for_a_control(part: str) -> bool:
    return parse(_UNSURE.sub("", part.strip())) is not None


def pair(words: str) -> Pair | str | None:
    """Two explicit state changes in order. Ambiguous control sequences stop here."""
    text = " ".join(words.split())
    if (
        len(_KINDS.findall(text)) < 2
        or not _JOIN.search(text)
        or not re.match(
            r"(?:(?:can|could|would) you )?(?:please )?"
            r"(?:do not|don['’]t|never|check|uncheck|clear|select|turn|press|click|"
            r"toggle|and check) ",
            text,
            re.I,
        )
    ):
        return None
    parts = _JOIN.split(text)
    # Words about buttons and switches ("turn the button copy and switch copy into two bullets") are
    # no request to press any: every part must name a control to act on.
    if not all(_asks_for_a_control(part) for part in parts[::2]):
        return None
    if len(parts) != 3:
        return _PAIR_HOLD
    left, join, right = parts
    # Parakeet can render "uncheck" as "and check". Never infer polarity there.
    if join.lower() == "and" and right.lower().startswith("check "):
        return _PAIR_HOLD
    first, second = parse(left), parse(right)
    if (
        not first
        or not second
        or not _EXPLICIT.match(left)
        or not _EXPLICIT.match(right)
        or first.label.casefold() == second.label.casefold()
        or any(
            t.role not in ("AXCheckBox", "AXSwitch")
            or t.desired is None
            or not t.matches(t.app or "", "")
            for t in (first, second)
        )
    ):
        return _PAIR_HOLD
    return Pair(first, second)


def checkbox_hold(words: str) -> str | None:
    """Never turn a negation or the speech recognizer's 'and check' into a click."""
    text = " ".join(words.casefold().replace("’", "'").split())
    match = re.fullmatch(
        r"(?:(?:can|could|would) you )?(?:please )?"
        r"(?:(and|an|on|in) (check .+)|(do not|don't|never) (.+))",
        text,
    )
    if not match:
        return None
    target = parse(match[2] or match[4])
    if not target or target.role != "AXCheckBox":
        return None
    if match[3]:
        return "I left the checkbox alone."
    return "I couldn’t tell whether you meant on or off. I left the checkbox alone."


def binary(value: object) -> int | None:
    """AXNumber is a JSON float at the API boundary. A mixed state is never off."""
    if isinstance(value, (float, int)) and not isinstance(value, bool) and value in (0, 1):
        return int(value)
    if isinstance(value, str) and value in ("0", "1"):
        return int(value)
    return None


def _named(item: JsonObject, control: Control) -> bool:
    return item.get("role") == control.role and any(
        isinstance(text, str) and text.casefold() == control.label.casefold()
        for text in (item.get("title"), item.get("description"))
    )


def find(items: list[JsonObject], control: Control) -> JsonObject | None:
    matches = [e for e in items if _named(e, control)]
    if len(matches) != 1:
        return None
    item = matches[0]
    if type(item.get("id")) is not int or item.get("enabled") is not True:
        return None
    if any(
        _PRIVATE.search(str(item.get(key, ""))) or _SENSITIVE.search(str(item.get(key, "")))
        for key in ("title", "description")
    ):
        return None
    if sum(e.get("id") == item["id"] for e in items) != 1:
        return None
    return item
