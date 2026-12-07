"""A card's heading as Atlas wrote it, checked before it is kept
(docs/adr/2026-10-14-card-headings-are-written-by-atlas-and-checked.md)."""

import re
from typing import Any, cast

MOST_CHARS = 70

_MARKS = re.compile(r"[*`]+|^\s*(?:#{1,6}|>)\s+")
_DASH = re.compile(r"\s*[—–]\s*")
_ADDRESS = re.compile(r"\S+@\S+\.\w+|https?://|www\.|\b[0-9a-f]{16,}\b", re.IGNORECASE)
_ATLAS_FIRST = re.compile(r"^\s*atlas\b", re.IGNORECASE)
_MACHINE = re.compile(
    r"\b(?:detected|generated|processed|pending|reminder|notification|fyi|approval|approve)\b",
    re.IGNORECASE,
)
_DOLLARS = re.compile(r"\$\s?(?P<digits>\d[\d,]*(?:\.\d+)?)\s?(?P<scale>[kKmMbB])?\b")
_FIGURE = re.compile(
    r"(?P<sign>\$\s?|\bUSD\s?)?(?<![\w.:])(?P<digits>\d+(?:,\d{3})*(?:\.\d+)?)"
    r"\s?(?P<scale>[kKmMbB](?![a-zA-Z]))?"
    r"(?P<word>\s?(?i:dollars|usd)\b)?(?![\w:])"
)
_SCALE = {"k": 1_000, "m": 1_000_000, "b": 1_000_000_000}
_DATE = re.compile(
    r"\b(?:\d{1,2}(?:st|nd|rd|th)?\s)?(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may"
    r"|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
    r"(?:\s\d{1,2}(?:st|nd|rd|th)?,?)?\s\d{4}\b"
    r"|\b\d{4}[-/]\d{1,2}[-/]\d{1,2}|\b\d{1,2}/\d{1,2}/\d{4}\b",
    re.IGNORECASE,
)
_ID = re.compile(
    r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b|\b[a-z][a-z0-9]*-\d+|#\d+", re.IGNORECASE
)
_WEB = re.compile(
    r"(?:https?://|www\.|(?<![\w.-])[\w.-]+\.[a-z]{2,}/)[^\s\"',?#{}\[\]]*"
    r"(?:[?#][^\s\"'{}\[\]]*)?",
    re.IGNORECASE,
)
_YEAR_OR_TIME = re.compile(r"(?:19|20)\d\d|\d{10,}(?:\.\d+)?")
_LABEL = re.compile(
    r"(?<![a-z0-9])(?:amount|arr|balance|budget|cost|deal|fee|mrr|payment|price|revenue|subtotal"
    r"|total|value)s?(?![a-z])[a-z_ ()]*?\\?\"?\s*(?:[:=|\t-]|\b(?:is|of)\b)\s*\\?\"?$",
    re.IGNORECASE,
)
_LABEL_REACH = 30
_WORD_NEXT = re.compile(r" +[a-z]", re.IGNORECASE)


def source_of(summary: str, payload: object, chat: str) -> str:
    """What a card came from as words, where a dollar figure its heading names must be written:
    its summary, the words in its payload (never its numbers, which may be cents, credits or
    counts), and the chat it was made in."""
    return "\n".join([summary, *_words(payload), chat])


def other_money(payload: object) -> bool:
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
    """Each dollar figure `text` names, as written, that `source` writes nowhere."""
    written = _figures(source)
    return [
        found.group(0)
        for found in _DOLLARS.finditer(text)
        if not any(_same(_amount(found), figure) for figure in written)
    ]


def _amount(found: re.Match[str]) -> tuple[float, float]:
    digits = found.group("digits").replace(",", "")
    scale = (found.group("scale") or "").lower()
    value = float(digits) * _SCALE.get(scale, 1)
    decimals = len(digits.partition(".")[2])
    step = _SCALE.get(scale, 1) / 10**decimals
    return value, step / 2 if scale else 0.5


def _figures(source: str) -> list[float]:
    unescaped = source.replace("\\n", "\n").replace("\\r", "\r").replace("\\t", "\t")
    text = _ID.sub(" ", _DATE.sub(" ", _WEB.sub(" ", unescaped)))
    figures: list[float] = []
    for found in _FIGURE.finditer(text):
        value = _amount(found)[0]
        money = found.group("sign") or found.group("scale") or found.group("word")
        if money or "," in found.group("digits") or _bare_amount(value, found, text):
            figures.append(value)
    return figures


def _bare_amount(value: float, found: re.Match[str], text: str) -> bool:
    if value < 1000:
        return False
    if not _YEAR_OR_TIME.fullmatch(found.group("digits")):
        return True
    labelled = _LABEL.search(text, max(0, found.start() - _LABEL_REACH), found.start())
    return bool(labelled) and not _WORD_NEXT.match(text, found.end())


def _same(written: tuple[float, float], figure: float) -> bool:
    value, slack = written
    return abs(value - figure) <= slack


def action_words(action: str) -> str:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", action)
    return " ".join(re.sub(r"[-_]+", " ", spaced).split()).lower()


# A wake-up card's heading until its run writes one, by what changed: in the rep's terms, with
# Atlas never its subject. `{app}` is the connection's app.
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

_PLACEHOLDERS = (*HOLDING.values(), "A meeting starts soon", "Follow unfinished outcome")


def holds_a_place(heading: str) -> bool:
    """Whether a heading only names what woke the work ("New mail in Google", "A Slack
    conversation moved"), which a card's own heading never may."""
    line = heading.strip().rstrip(".").casefold()
    return any(
        re.fullmatch(re.escape(text.casefold()).replace(re.escape("{app}"), ".+"), line)
        for text in _PLACEHOLDERS
    )
