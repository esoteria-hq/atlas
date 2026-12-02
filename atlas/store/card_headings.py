"""A card's heading as Atlas wrote it, checked before it is kept: the card's first line, saying
what it does and why in the rep's terms ("Reply to Priya to lock in the $30k pilot").

The model writes it with the card (`heading` on every tool that makes one); this code stands
between the model and the card
(docs/adr/2026-10-14-card-headings-are-written-by-atlas-and-checked.md). It tidies what is safely
tidied: markdown marks, a trailing full stop, dashes. It refuses the heading for what can't be
tidied without changing what it says: past its length, an email address, link or id, Atlas as its
subject, a machine word, or a dollar figure written nowhere in the card or the chat it came from,
since an invented number on the card the rep approves is the one lie it can't carry. A refused
heading leaves the card to say what it does from its own fields."""

import re
from typing import Any, cast

# The most a heading may be: the model is asked for 60, and one past this is refused (a cut
# heading would say less than Atlas meant).
MOST_CHARS = 70

# Markdown's marks: bold and code anywhere, a heading's or quote's at the start. A channel's "#"
# and a name's "_" are words.
_MARKS = re.compile(r"[*`]+|^\s*(?:#{1,6}|>)\s+")
_DASH = re.compile(r"\s*[—–]\s*")
_ADDRESS = re.compile(r"\S+@\S+\.\w+|https?://|www\.|\b[0-9a-f]{16,}\b", re.IGNORECASE)
_ATLAS_FIRST = re.compile(r"^\s*atlas\b", re.IGNORECASE)
_MACHINE = re.compile(
    r"\b(?:detected|generated|processed|pending|reminder|notification|fyi|approval|approve)\b",
    re.IGNORECASE,
)
# A dollar figure: "$30k", "$30,000", "$1.2M", "$450".
_DOLLARS = re.compile(r"\$\s?(?P<digits>\d[\d,]*(?:\.\d+)?)\s?(?P<scale>[kKmMbB])?\b")
# Money as what the card came from writes it: "$30,000", "30k", "30,000", "USD 30000", "30000
# dollars". A bare small number (a date's "14", a count, a time) is never a dollar figure.
_FIGURE = re.compile(
    r"(?P<sign>\$|\bUSD\s?)?(?<![\w.:])(?P<digits>\d[\d,]*(?:\.\d+)?)"
    r"\s?(?P<scale>[kKmMbB](?![a-zA-Z]))?"
    r"(?P<word>\s?(?:dollars|USD)\b)?(?![\d:])"
)
_SCALE = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000}


def source_of(summary: str, payload: object, chat: str) -> str:
    """What a card came from as words, where a dollar figure its heading names must be written:
    its summary, the words in its payload (never its numbers, which may be cents, credits or
    counts), and the chat it was made in."""
    return "\n".join([summary, *_words(payload), chat])


def other_money(payload: object) -> bool:
    """Whether the card's money is in a currency other than dollars, where "$" can't be right."""
    if isinstance(payload, dict):
        named = cast(dict[str, Any], payload)
        currency = named.get("currency")
        if isinstance(currency, str) and currency.strip().upper() not in ("", "USD"):
            return True
        return any(other_money(value) for value in named.values())
    if isinstance(payload, list):
        return any(other_money(value) for value in cast(list[Any], payload))
    return False


def _words(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [w for item in cast(dict[str, Any], value).values() for w in _words(item)]
    if isinstance(value, list):
        return [w for item in cast(list[Any], value) for w in _words(item)]
    return []


def checked(heading: object, source: str, *, other_currency: bool = False) -> str | None:
    """`heading` tidied for the card, or None when it can't be kept. `source` is everything the
    card came from as words (`source_of`), where any dollar figure the heading names must be
    written; `other_currency` refuses any dollar figure, the card's money being in another."""
    if not isinstance(heading, str):
        return None
    line = " ".join(_DASH.sub(", ", _MARKS.sub("", heading)).split())
    line = line.replace("’", "'").replace("“", '"').replace("”", '"')
    line = line.rstrip(".!?;:, ").strip()
    if not line or _ADDRESS.search(line) or _ATLAS_FIRST.match(line) or _MACHINE.search(line):
        return None
    if other_currency and _DOLLARS.search(line):
        return None
    written = _figures(source)
    for dollars in _DOLLARS.finditer(line):
        if not any(_same(_amount(dollars), figure) for figure in written):
            return None
    if len(line) > MOST_CHARS:
        return None
    return line[:1].upper() + line[1:]


def unwritten_dollars(text: str, source: str) -> list[str]:
    """Each dollar figure `text` names, as written, that `source` writes nowhere: the check
    `checked` makes of a heading, for longer words Atlas puts on a card."""
    written = _figures(source)
    return [
        found.group(0)
        for found in _DOLLARS.finditer(text)
        if not any(_same(_amount(found), figure) for figure in written)
    ]


def _amount(found: re.Match[str]) -> tuple[float, float]:
    """A figure as its value and how precisely it was written: "$30k" is 30,000 give or take
    500, "$30,250" is exact."""
    digits = found.group("digits").replace(",", "")
    scale = (found.group("scale") or "").lower()
    value = float(digits) * _SCALE.get(scale, 1)
    decimals = len(digits.partition(".")[2])
    step = _SCALE.get(scale, 1) / 10**decimals
    return value, step / 2 if scale else 0.5


def _figures(source: str) -> list[float]:
    """Each amount of money `source` writes: with a sign or currency, a k/M/B, thousands
    grouped, or 1,000 or more."""
    figures: list[float] = []
    for found in _FIGURE.finditer(source):
        digits = found.group("digits")
        money = found.group("sign") or found.group("scale") or found.group("word") or "," in digits
        value = float(digits.replace(",", ""))
        if money or value >= 1000:
            figures.append(_amount(found)[0])
    return figures


def _same(written: tuple[float, float], figure: float) -> bool:
    value, slack = written
    return abs(value - figure) <= slack


def action_words(action: str) -> str:
    """An app's own name for an action as words: "addLeadsToCampaign" and "Start-Sequence" read
    as "add leads to campaign" and "start sequence"."""
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", action)
    return " ".join(re.sub(r"[-_]+", " ", spaced).split()).lower()


# A wake-up card's heading until its run writes one, by what changed: in the rep's terms, with
# Atlas never its subject (GLOSSARY: Card heading). `{app}` is the connection's app.
HOLDING: dict[str, str] = {
    "atlas.check": "Something you have going on needs a look",
    "atlas.commitment": "A promise to follow through on",
    "atlas.meeting": "A meeting to follow up",
    "atlas.round": "Something you have going on needs a look",
    "business.changed": "A change in {app}",
    "connection.ready": "Your {app} connection is ready",
    "connection.discovery": "Looking for useful work in your mail",
    "custom.webhook": "Your webhook reported a change",
    "declared.changed": "A change in {app}",
    "device.file": "A file changed on your Mac",
    "device.imessage": "A new iMessage",
    "device.note": "A note changed on your Mac",
    "device.obsidian": "An Obsidian note changed",
    "device.ready": "Your Mac is connected",
    "google.calendar": "Your Google Calendar changed",
    "google.chat": "A new Google Chat message",
    "google.drive": "Your Google Drive changed",
    "google.meet": "A Google Meet meeting",
    "graph.calendar": "Your Outlook calendar changed",
    "graph.drive": "Your OneDrive changed",
    "graph.mail": "New mail in Outlook",
    "graph.teams": "A new Teams message",
    "graph.transcripts": "A Teams meeting transcript",
    "linear.issue": "An issue changed in Linear",
    "mail.changed": "New mail in {app}",
    "slack.thread": "A Slack conversation moved",
}

# Every heading that only holds a card's place: each wake-up's, the approaching meeting's, and
# the name an Open item's check once had.
_PLACEHOLDERS = (*HOLDING.values(), "A meeting starts soon", "Follow unfinished outcome")


def holds_a_place(heading: str) -> bool:
    """Whether a heading only names what woke the work ("New mail in Google", "A Slack
    conversation moved"), which a card's own heading never may (.scratch/proactivity/spec.md)."""
    line = heading.strip().rstrip(".").casefold()
    return any(
        re.fullmatch(re.escape(text.casefold()).replace(re.escape("{app}"), ".+"), line)
        for text in _PLACEHOLDERS
    )
