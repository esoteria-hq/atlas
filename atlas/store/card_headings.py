"""A card's heading as Atlas wrote it, checked before it is kept
(docs/adr/2026-10-14-card-headings-are-written-by-atlas-and-checked.md)."""

import csv
import json
import re
from collections.abc import Iterator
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
    r"(?P<sign>\$\s?|\bUSD\s?)?(?<![\w.])(?<![^\"]:)(?P<digits>\d+(?:,\d{3})*(?:\.\d+)?)"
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
_YEAR_SPAN = re.compile(r"\b(?:19|20)\d\d[^\S\n]?[-–/][^\S\n]?(?:(?:19|20)\d\d|\d\d)\b")
_YEAR_OR_TIME = re.compile(r"(?:19|20)\d\d|\d{10,}(?:\.\d+)?")
_MONEY = (
    r"amount|arr|mrr|acv|tcv|balance|budget|commission|cost|deal[ _]size|deposit|discount|fee"
    r"|payment|pipeline|price|refund|revenue|salary|spend|subtotal|total|usd|value"
)
_LABEL = re.compile(
    rf"(?<![a-z0-9])(?:{_MONEY})s?(?![a-z])"
    r"(?:[a-z0-9_ ()$]*?\\?[\"']?[^\S\n]*[:=|\t][^\S\n]*\n?|[a-z_ ()]*?[^\S\n]*(?:-|\bis\b|\bof\b))"
    r"[^\S\n]*\\?[\"']?\Z",
    re.IGNORECASE,
)
_NOT_MONEY = re.compile(
    r"(?<![a-z])(?<!per )(?<!per_)(?:years?|dates?|days?|ids?|numbers?|no|count|names?|stage|qty"
    r"|quantity|seats?|units?|cents|minor|percent|pct|versions?|codes?|zip|phone|time)(?![a-z])",
    re.IGNORECASE,
)
_PRICED = re.compile(
    r"(?<![a-z])(?:costs?|costing|priced at|worth|paid|pays|owes?|owed|charged|spent|totals"
    r"|totall?ing|comes to|came (?:in at|to))[^\S\n]+\Z",
    re.IGNORECASE,
)
_MONEY_BEFORE = re.compile(rf"(?<![a-z0-9])(?:{_MONEY})s?[^\S\n]+\Z", re.IGNORECASE)
_MONEY_AFTER = re.compile(
    r"[^\S\n]+(?:in[^\S\n]+)?(?:arr|mrr|acv|tcv|revenue|budget)(?![a-z])", re.I
)
_YEAR_ENDS = re.compile(
    r"[^\S\n]*(?:[\r\n.,;)|\"'}\]/]|\Z)|[^\S\n]+(?:per|a|an|each|every|annually|monthly|yearly"
    r"|quarterly|upfront|flat)(?![a-z])",
    re.IGNORECASE,
)
_LABEL_REACH = 30
_JSON = json.JSONDecoder()
_JSON_LINE = re.compile(r"\s*(?=[\[{])")
_JSON_TEXT = re.compile(r"\{[^\S\n]*\"|\[[^\S\n]*[\[{\"]")
_ESCAPE = re.compile(r"\\(?:u([0-9a-fA-F]{4})|(.))", re.DOTALL)
_ESCAPED = {"n": "\n", "r": "\r", "t": "\t", "b": " ", "f": " "}
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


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
    if unwritten_dollars(line, source):
        return None
    if len(line) > MOST_CHARS:
        return None
    return line[:1].upper() + line[1:]


def unwritten_dollars(text: str, source: str) -> list[str]:
    """Each dollar figure `text` names, as written, that `source` writes nowhere."""
    named = [(found.group(0), _amount(found)) for found in _DOLLARS.finditer(text)]
    if not named:
        return []
    written = _figures(source, [amount for _, amount in named])
    return [said for said, amount in named if not any(_same(amount, figure) for figure in written)]


def _amount(found: re.Match[str]) -> tuple[float, float]:
    digits = found.group("digits").replace(",", "")
    scale = (found.group("scale") or "").lower()
    value = float(digits) * _SCALE.get(scale, 1)
    decimals = len(digits.partition(".")[2])
    step = _SCALE.get(scale, 1) / 10**decimals
    return value, step / 2 if scale else 0.5


def _figures(source: str, named: list[tuple[float, float]]) -> list[float]:
    """The dollar amounts `source` writes that come to one of the `named` amounts: a figure with a
    money mark, a k/M/B scale or thousands grouping, or a bare number of 1,000 or more that a money
    label, a price word or a sheet's money column goes with. Any other bare number may be a phone,
    a ZIP code, an order or a time."""
    read = _tables(_decoded(source))
    text = _YEAR_SPAN.sub(" ", _ID.sub(" ", _DATE.sub(" ", _WEB.sub(" ", read))))
    figures: list[float] = []
    for found in _FIGURE.finditer(text):
        value = _amount(found)[0]
        if not any(_same(amount, value) for amount in named):
            continue
        money = found.group("sign") or found.group("scale") or found.group("word")
        if money or "," in found.group("digits") or (value >= 1000 and _labelled(found, text)):
            figures.append(value)
    return figures


def _labelled(found: re.Match[str], text: str) -> bool:
    start, end = found.start(), found.end()
    reach = max(0, start - _LABEL_REACH)
    label = _LABEL.search(text, reach, start)
    if label and _NOT_MONEY.search(label.group(0)):
        label = None
    if not _YEAR_OR_TIME.fullmatch(found.group("digits")):
        return bool(
            label
            or _PRICED.search(text, reach, start)
            or _MONEY_BEFORE.search(text, reach, start)
            or _MONEY_AFTER.match(text, end)
        )
    labelled = (label and "\n" not in label.group(0)) or _PRICED.search(text, reach, start)
    return bool(labelled) and bool(_YEAR_ENDS.match(text, end))


def _decoded(text: str) -> str:
    """`text` with each line that holds JSON (a tool result) laid out a value a line,
    `key: value`, so its escaped line breaks, slashes and quotes read as written and its keys as
    labels; a cut-off line of JSON has its escapes read. A backslash anywhere else is only a
    backslash."""
    return "\n".join(_line_decoded(line) for line in text.split("\n"))


def _line_decoded(line: str) -> str:
    start = _JSON_LINE.match(line)
    if not start:
        return line
    try:
        value, end = _JSON.raw_decode(line, start.end())
    except (ValueError, RecursionError):
        return _ESCAPE.sub(_unescaped, line) if _JSON_TEXT.match(line, start.end()) else line
    return "\n".join([*_laid_out(value), line[end:]])


def _unescaped(escape: re.Match[str]) -> str:
    code, char = escape.groups()
    return chr(int(code, 16)) if code else _ESCAPED.get(char, char)


def _laid_out(value: object, key: str = "", in_rows: bool = False) -> Iterator[str]:
    named = f"{key}: " if key else ""
    if isinstance(value, dict):
        for name, item in cast(dict[str, Any], value).items():
            yield from _laid_out(item, _CAMEL.sub(" ", name))
    elif isinstance(value, list):
        items = cast(list[Any], value)
        if in_rows and all(isinstance(item, str | int | float) for item in items):
            yield "\t".join(str(item) for item in items if not isinstance(item, bool))
        else:
            for item in items:
                yield from _laid_out(item, key, in_rows=True)
    elif isinstance(value, str):
        words = _decoded(value)
        yield f"{key}:\n{words}" if key and "\n" in words else named + words
    elif isinstance(value, int | float) and not isinstance(value, bool):
        yield f"{named}{value}"


def _tables(text: str) -> str:
    """`text` with each row under a header that names money followed by its cells as
    `header: cell` lines, so a sheet's amount reads under its column's label."""
    lines: list[str] = []
    header: list[str] = []
    for line in text.split("\n"):
        lines.append(line)
        cells = _cells(line)
        if header and len(cells) == len(header):
            lines += [f"{name}: {cell}" for name, cell in zip(header, cells, strict=True) if cell]
        elif len(cells) > 1 and any(_names_money(cell) for cell in cells):
            header = cells
        else:
            header = []
    return "\n".join(lines)


def _cells(line: str) -> list[str]:
    row = line.strip()
    if row.startswith("|"):
        return [cell.strip() for cell in row.strip("|").split("|")]
    if "\t" in row:
        return [cell.strip() for cell in row.split("\t")]
    if "," not in row:
        return []
    try:
        return [cell.strip() for cell in next(csv.reader([row]))]
    except csv.Error:
        return []


def _names_money(cell: str) -> bool:
    label = _LABEL.search(cell + ":") if len(cell) <= _LABEL_REACH else None
    return bool(label) and not _NOT_MONEY.search(cell)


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
