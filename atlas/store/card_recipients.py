"""Who a card reaches, by its payload: one answer per kind (`reach`), which the click-only test,
a card's worth, What Atlas did's receipt and the model's outcome line all read. An email reaches
its To, Cc and Bcc; an invite its guests (and those taken off it) but the user's own account; a
text its person and, in a group, everyone in it. A Slack message names a channel or the people's
Slack ids, not addresses, so it reaches its conversation; a CRM change its record; a send on a
website its site; any other card reaches no one by address and names no place. A card that
changes only what the user keeps with Atlas (`keeps_with_atlas`: a Rolodex delete, a skill saved)
reaches no one at all."""

import re
from dataclasses import dataclass
from email.utils import getaddresses, parseaddr
from typing import Any, assert_never, cast
from urllib.parse import urlsplit

from atlas.card_kinds import CardKind
from atlas.store.approvals import JsonObject
from atlas.store.trail import line
from atlas.tool_names import old_names


@dataclass(frozen=True)
class Reach:
    """Who or what one card reaches: `people` by address or number, in the payload's order; or
    else `place`, the one place it names (a Slack conversation's label, a CRM record's name, a
    website's host), and `within`, where that place is (the Slack workspace, the CRM)."""

    people: tuple[str, ...] = ()
    place: str | None = None
    within: str | None = None


_NOBODY = Reach()
_ONE_ADDRESS = re.compile(r"[^@\s<>,]+@[^@\s<>,]+\.[^@\s<>,.]+")
_SEPARATORS = re.compile(r"\s*[;,][\s;,]*")

# The held writes that change only what the user keeps with Atlas: a Rolodex delete or forget
# (its `tool.action` card names the tool, or one of its old names), a skill saved and a Lessons
# offer's change.
_KEEPS_WITH_ATLAS_TOOLS = frozenset({"UpdateRolodex", *old_names("UpdateRolodex")})
# `keeps_with_atlas` over the approvals row `a`, for a query that counts cards.
KEEPS_WITH_ATLAS = (
    "(a.kind IN ('skill.save', 'lessons.offer') OR (a.kind = 'tool.action'"
    " AND json_extract(a.payload, '$.tool')"
    f" IN ({', '.join(repr(tool) for tool in sorted(_KEEPS_WITH_ATLAS_TOOLS))})))"
)


def keeps_with_atlas(kind: CardKind, payload: JsonObject) -> bool:
    """Whether a card of `kind` changes only what the user keeps with Atlas (their Rolodex, their
    skills): it reaches no one and has no money of its own, so What Atlas did says it done for
    the user, never sent, and it is none of the month's answers."""
    return kind in ("skill.save", "lessons.offer") or (
        kind == "tool.action" and payload.get("tool") in _KEEPS_WITH_ATLAS_TOOLS
    )


def reach(kind: CardKind, payload: JsonObject, account: str = "") -> Reach:
    """Who or what a card of `kind` reaches; `account` is the user's own, which an invite leaves
    out and a Slack message or CRM change is in when its payload doesn't say. A kind with no case
    fails type checking at `assert_never`."""
    match kind:
        case "email.send":
            written = [*strings(payload.get("to")), *strings(payload.get("cc"))]
            return Reach(tuple(addresses([*written, *strings(payload.get("bcc"))])))
        case "calendar.change":
            # Guests taken off an event are told too.
            invited = [*strings(payload.get("attendees")), *strings(payload.get("removed"))]
            return Reach(tuple(guest for guest in invited if guest.lower() != account.lower()))
        case "imessage.send":
            return Reach((*strings([payload.get("to")]), *strings(payload.get("people"))))
        case "slack.send":
            destination = payload.get("destination")
            shown = cast(JsonObject, destination) if isinstance(destination, dict) else {}
            return Reach(
                place=str(shown.get("label", "")), within=str(payload.get("workspace", account))
            )
        case "crm.change":
            return Reach(
                place=str(payload.get("name", "")), within=str(payload.get("crm", account))
            )
        case "browser.send":
            return Reach(place=website_host(payload))
        case (
            "google.request"
            | "microsoft.request"
            | "notes.append"
            | "credits.spend"
            | "instantly.send"
            | "app.launch"
            | "finance.write"
            | "finance.buy"
            | "tool.action"
            | "sales.quote"
            | "rule.change"
            | "auto_review.action"
            | "mac_app.use"
            | "skill.save"
            | "lessons.offer"
        ):
            return _NOBODY
        case _:
            assert_never(kind)


def recipients(kind: CardKind, payload: JsonObject, account: str = "") -> list[str]:
    """The addresses and numbers the card reaches (`reach`), each once (by case), in the
    payload's order. `account` is the user's own, which an invite leaves out."""
    reached = reach(kind, payload, account).people
    whole = [_whole_number(each) for each in reached]
    once: dict[str, str] = {}
    for each in reached:
        once.setdefault(_same_one(each, whole), each)
    return list(once.values())


def website_host(payload: JsonObject) -> str:
    """The site a website card sends on, by its page's host."""
    url = str(payload.get("url", ""))
    return urlsplit(url).hostname or line(url)


def addresses(written: list[str]) -> list[str]:
    """Each person in `written`, one per address, as mail apps read a To box: an entry holding
    many ("Bob <bob@x.com>, Carol <carol@y.com>", or joined with ";") is each of its people's
    addresses, and one that isn't only addresses (a group's name) is itself, as written."""
    found: list[str] = []
    for entry in written:
        # One ", " between people however they were joined: Python reads none past a stray one.
        header = _SEPARATORS.sub(", ", entry).strip(", ")
        parts = [address for _, address in getaddresses([header]) if address]
        if parts and all("@" in part for part in parts):
            found.extend(parts)
        elif entry.strip():
            found.append(entry.strip())
    return found


def entries(written: list[str]) -> list[str]:
    """`written` as a To, Cc or guest list an email or invite carries, one entry a person: an
    entry holding many people (`addresses`) is each of their addresses, and any other entry is
    itself as written ("Dana <dana@x.io>", a group's name), less a "," or ";" left at its ends."""
    found: list[str] = []
    for entry in written:
        people = addresses([entry])
        one = entry.strip(" ,;")
        found.extend(people if len(people) > 1 else [one] if one else [])
    return found


def one_address(written: str) -> bool:
    """Whether a To, Cc or Bcc entry is exactly one email address ("dana@x.io", "Dana
    <dana@x.io>"), the only entry an email Atlas sends carries (`approvals.carrying`)."""
    address = parseaddr(written)[1] or written
    return _ONE_ADDRESS.fullmatch(address.strip()) is not None


def _same_one(reached: str, whole: list[str | None]) -> str:
    """Who `reached` is, for counting each once: an address by its letters; a number with its
    country by every digit, so two countries' numbers sharing their last ten digits are two
    people; a number without one by its last ten digits, as the same person as the one number
    with its country among `whole` that ends in them ("(415) 555-0123" and "+14155550123")."""
    digits = re.sub(r"\D", "", reached)
    if "@" in reached or len(digits) < 7:
        return reached.lower()
    if (own := _whole_number(reached)) is not None:
        return own
    ending = [number for number in dict.fromkeys(whole) if number and number.endswith(digits[-10:])]
    return ending[0] if len(ending) == 1 else f"national:{digits[-10:]}"


def _whole_number(reached: str) -> str | None:
    """Every digit of a number written with its country ("+1 415…"); None for anything else."""
    digits = re.sub(r"\D", "", reached)
    return digits if reached.strip().startswith("+") and "@" not in reached and digits else None


def strings(given: object) -> list[str]:
    """Each non-empty string of a payload's list; anything but a list holds none."""
    if not isinstance(given, list):
        return []
    return [each for each in cast(list[Any], given) if isinstance(each, str) and each]
