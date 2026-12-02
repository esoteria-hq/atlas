"""What a card's How? says, in the user's words: how its money was worked out and what research
quoted, never the engine's arithmetic, field names, ids, paths, JSON, YAML or CSV (live 2026-11-03
it read "Finite summary quantity: None"; live 2026-11-07 its From row read `"attachments": []`,
then a deal's YAML, a CSV row and "people/marcus-lee"; later an event record's name, id and
times, and Markdown's asterisks and headings). A passage of fields is named, not quoted
(`named_in`); an event record is named for what it is, with one plain sentence from it
(`recorded`); Markdown reads as its plain words."""

import json
import re
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache

from atlas.memory.addressing import as_you
from atlas.store.financial_models import AmountInputs
from atlas.store.rolodex_top_block import FOLDERS

# The words a finding says, kept as said: every look at the money, the routines and the cards says
# each shown finding's words again, nearly half of what a look at the money cost (0.7 s of 1.5 s
# on 400 findings, ESO-185). About 15 strings a finding, a few hundred characters each.
_SAID_AGAIN = lru_cache(maxsize=16_384)

# What the figure rests on, by `basis`.
_BASIS = {
    "observed": "Read from the source.",
    "estimated": "An estimate.",
    "user": "Your figure.",
}


def worked_out(amount: AmountInputs) -> str:
    """Like "120 EUR each for 3, less 60 EUR it would have been anyway: 300 EUR a month, for 12
    months. An estimate." """
    money = amount.currency
    said = money_words(amount.unit_amount / amount.unit_divisor, money)
    if amount.quantity != 1:
        said += f" each for {_number(amount.quantity)}"
    less: list[str] = []
    if amount.baseline:
        anyway = money_words(amount.baseline / amount.baseline_divisor, money)
        less.append(f"{anyway} it would have been anyway")
    if amount.direct_cost:
        less.append(
            f"{money_words(amount.direct_cost / amount.cost_divisor, money)} in direct costs"
        )
    if less:
        said += ", less " + " and ".join(less)
    said += f": {money_words(amount.net(), money)}{_how_often(amount)}."
    if amount.method != "direct":
        said += (
            f" The price is the {amount.method} of {len(amount.comparables)} comparable prices:"
            f" {amount.comparability.rstrip('.')}."
        )
    return f"{said} {_BASIS[amount.basis]}"


def _how_often(amount: AmountInputs) -> str:
    """ ", once", " a month", or " a month, for 12 months", after the figure."""
    if amount.cadence == "once":
        return ", once"
    if amount.aggregate_quantity is None:
        return f" a {amount.cadence}"
    return f" a {amount.cadence}, for {_number(amount.aggregate_quantity)} {amount.cadence}s"


def _number(value: Decimal) -> str:
    """A whole number with its thousands marked, else up to two places."""
    whole = value.to_integral_value()
    return f"{whole:,}" if value == whole else f"{value:,.2f}"


# The currencies the app shows by their sign, as Home and the cards do ("$40,000"); any other
# reads with its code after the figure ("9,500 CHF").
_SIGNS = {"USD": "$", "EUR": "€", "GBP": "£"}


def money_words(value: Decimal, currency: str) -> str:
    """An amount as the app shows it: "$40,000", "£1,250.50", "-$50", "9,500 CHF"."""
    sign = _SIGNS.get(currency)
    if sign is None:
        return f"{_number(value)} {currency}"
    return f"{'-' if value < 0 else ''}{sign}{_number(abs(value))}"


_STRING = r'"(?:[^"\\]|\\.)*"'
# A JSON member as research read it: `"key": value`, its value a string, a number or word, a list
# of strings, numbers or words (`"to": ["marcus@globex.com"]`), or an empty object.
_MEMBER = re.compile(
    rf"({_STRING})\s*:\s*({_STRING}|\[\s*(?:(?:{_STRING}|[-\w.]+)\s*,?\s*)*\]|\{{\s*\}}|[-\w.]+)"
)
# A member that only identifies a record (`"id": "seed-globex"`, `"session_id": …`).
_ID_KEY = re.compile(r'"(?:[a-z_]*_)?ids?"')
# A moment as a record keeps it (`2026-11-07T09:00:00+00:00`, `2026-11-07 14:30 IST`).
_STAMP = re.compile(
    r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2}|\s[A-Z]{2,5}\b)?"
)
# What only the engine reads: a long run of digits (a record's number), a hash, or a field or call
# name (`amount_cents`, `call_crm`); never part of an address or link.
_ID = r"(?<![\w@./-])(?:\d{7,}|[0-9a-f]{16,}|[a-z][a-z0-9]*(?:_[a-z0-9]+)+)(?![\w@/-])"
_IDS = re.compile(_ID)
_KEYED = re.compile(_ID + r"\s*:\s*")
# A Rolodex page's path, as a link or alone (`[[people/marcus-lee]]`, `companies/acme.md`), and a
# source note's (`raw/2026/11/gm-18c2.md`).
_FOLDERS = "|".join(FOLDERS)
_PAGE = re.compile(
    rf"\[\[\s*(?:{_FOLDERS})/([a-z0-9][a-z0-9-]*)(?:\.md)?\s*\]\]"
    rf"|(?<![\w./-])(?:{_FOLDERS})/([a-z0-9][a-z0-9-]*)(?:\.md)?(?![\w/-])"
)
_NOTE = re.compile(r"(?<![\w./-])(?:\.\./)*raw/[\w./-]+")
# A markdown link, which reads as its words; a JSON key left before a value of fields.
_LINK = re.compile(r"\[([^\]\n]+)\]\([^)\n]*\)")
_KEY = re.compile(rf"{_STRING}\s*:\s*")
_UNSPOKEN = re.compile(f"{_ID}|{_PAGE.pattern}|{_NOTE.pattern}")
# A field's coded value ("grow", "negotiating", "meeting.write_up.ready"), not words.
_CODE = re.compile(r"[a-z]+|[a-z_]+(?:\.[a-z_]+){2,}")
# A passage of fields rather than words: a YAML field (`stage: negotiating`, `- name: Acme pilot`;
# two make a block), or a CSV row (cells joined by commas with no space after any).
_YAML_FIELD = re.compile(r"(?:^|\s)-?\s*[a-z][a-z0-9_]*:(?=\s|$)", re.MULTILINE)
_CSV_ROW = re.compile(r"^[^,\n]*(?:,(?!\s)[^,\n]*){3,}$", re.MULTILINE)
# What a passage of fields is about: its name, title or subject, in YAML or JSON.
_NAMED = re.compile(
    r'(?<![\w])"?(?:name|title|subject)"?\s*:\s*"?([^"\n]+?)\s*'
    r'(?="|,\s*"|\n|$|\s+-?\s*[a-z][a-z0-9_]*:\s)'
)
_A_DEAL = re.compile(r'(?<![\w])"?(?:stage|amount|crm_stage)"?\s*:')


@_SAID_AGAIN
def in_words(quote: str) -> str:
    """A passage research quoted as the user reads it under How?: each JSON member as its words
    (`"name": "Acme pilot"` reads "Acme pilot"), a Rolodex page's path as the name it gives, with
    no ids, field names, codes, brackets or escaped quotes; empty when it holds no words
    (`"attachments": []`) or is fields rather than words (a YAML block, a CSV row, a JSON object),
    which `named_in` names instead. Markdown reads as its plain words, and a member that only
    identifies its record, or a moment as a record keeps it, reads as nothing."""
    text = _unescaped(quote)
    if _fields(text):
        return ""
    # Of several members, only those that say something read: a record's other values alone are
    # its fields (live 2026-11-07 From read "USD, Acme pilot" and "... ... Globex renewal").
    several = len(_MEMBER.findall(text)) > 1

    def member_words(member: re.Match[str]) -> str:
        said = "" if _ID_KEY.fullmatch(member.group(1)) else _words(member.group(2))
        return "" if several and not _says_something(said) else said

    text = _MEMBER.sub(member_words, text)
    text = _PAGE.sub(lambda page: _deslugged(page.group(1) or page.group(2)), text)
    text = _plain(_KEY.sub("", _STAMP.sub("", text)))
    text = _KEYED.sub("", _NOTE.sub("", text))
    text = re.sub(r"[\[\]{}]", " ", _IDS.sub("", text))
    text = re.sub(r"\(\s*\)", "", " ".join(text.split()))
    text = re.sub(r"(\.\.\.|…|[.!?])\s*,", r"\1", re.sub(r"\s*,(\s*,)+", ",", text))
    # An elision left joining nothing goes: several in a row are one, and none opens the words.
    text = _ELISION_OPENS.sub("", _ELISIONS.sub(r"\1 ", text))
    return re.sub(r"\s+([,;:)]|\.(?!\.))", r"\1", text).strip(" ,:;-")


_ELISIONS = re.compile(r"(\.\.\.|…)(?:[\s,]*(?:\.\.\.|…))+\s*")
_ELISION_OPENS = re.compile(r"^[\s,]*(?:\.\.\.|…)\s*")
# A sentence's worth of words, which a record's member says rather than names.
_SENTENCE_WORDS = 6


def _says_something(words: str) -> bool:
    """Whether a member's words are a sentence ("Numbers for 40 more seats."), not a value a
    record names ("USD", "Acme pilot")."""
    said = words.strip().rstrip("\"'”’)")
    return said.endswith((".", "!", "?", "…")) or len(said.split()) >= _SENTENCE_WORDS


@_SAID_AGAIN
def recorded(quote: str) -> tuple[str, str] | None:
    """What an event record research quoted is, as the user knows it ("The Globex renewal
    call's write-up"), and at most one plain sentence from it; None when the quote is no event
    record. A record of a kind with no words reads as an update, with nothing from it."""
    text = _unescaped(quote)
    event = _EVENT.search(text)
    if event is None:
        return None
    kind = _EVENTS.get(event.group(1))
    if kind is None:
        return _AN_UPDATE, ""
    name = _value(text, kind.named_by)
    said = in_words(_sentence(_value(text, kind.quotes) or ""))
    return (kind.named.format(name) if name else kind.unnamed), said


@_SAID_AGAIN
def named_in(quote: str) -> str | None:
    """What a passage of fields is about, as the user names it: "the Acme pilot deal" for a
    deal's fields, else the name, title or subject it gives; None for words, or fields that
    name nothing."""
    text = _unescaped(quote)
    if not _fields(text) or not (found := _NAMED.search(text)):
        return None
    name = _PAGE.sub(lambda page: _deslugged(page.group(1) or page.group(2)), found.group(1))
    return f"the {name} deal" if _A_DEAL.search(text) else name


def _fields(text: str) -> bool:
    stripped = text.strip()
    return (
        (stripped[:1] in "{[" and not stripped.startswith("[["))
        or len(_YAML_FIELD.findall(text)) >= 2
        or bool(_CSV_ROW.search(text))
    )


def _deslugged(slug: str) -> str:
    """A page's name from its file's: `marcus-lee` reads "Marcus Lee"."""
    return " ".join(word.capitalize() for word in slug.split("-"))


def _words(value: str) -> str:
    if value.startswith("["):
        said = [_words(each) for each in re.findall(_STRING, value)]
        return f" {', '.join(each.strip() for each in said if each.strip())} "
    if not value.startswith('"'):
        return ""
    try:
        said = str(json.loads(value))
    except ValueError:
        said = value.strip('"')
    unspoken = _CODE.fullmatch(said) or _IDS.fullmatch(said) or _STAMP.fullmatch(said)
    return "" if unspoken else f" {_plain(said)} "


def _unescaped(quote: str) -> str:
    """A quote copied from inside a JSON text (`\\"to\\": …`, `\\n`) as the text it is."""
    text = quote
    while '\\"' in text:
        try:
            text = str(json.loads(f'"{text}"'))
        except ValueError:
            return text.replace('\\"', '"')
    return text


# An event record Atlas was handed (`promise_observations`), by its `event`: how it is named, from
# which of its fields, when that field is not in the quote, and the field one sentence comes from.
@dataclass(frozen=True)
class _Event:
    named: str
    named_by: str
    unnamed: str
    quotes: str


_EVENT = re.compile(r'"event"\s*:\s*"([a-z_]+(?:\.[a-z_]+)+)"')
_EVENTS = {
    "meeting.write_up.ready": _Event(
        "The {}'s write-up", "title", "A meeting's write-up", "write_up"
    ),
    "quoted_promise.changed": _Event(
        "A promise on {}'s page", "person", "A promise in your Rolodex", "what"
    ),
}
_AN_UPDATE = "An update Atlas read"
# The longest sentence From takes from a record.
_SENTENCE_CHARS = 200


def _value(text: str, key: str) -> str | None:
    """The words of the record's first string member called `key`, its end cut off or not."""
    found = re.search(rf'"{key}"\s*:\s*"((?:[^"\\]|\\.)*)', text)
    if found is None:
        return None
    try:
        said = str(json.loads(f'"{found.group(1)}"'))
    except ValueError:
        said = found.group(1)
    return said.strip() or None


def _sentence(text: str) -> str:
    """The first sentence of a passage's words, past its headings."""
    lines = [_line(each) for each in text.splitlines()]
    words = " ".join(said for said, joiner in lines if said and joiner != ":")
    first = re.match(r".+?[.!?](?=\s|$)", _plain(words))
    said = first.group(0) if first else _plain(words)
    if len(said) <= _SENTENCE_CHARS:
        return said
    return said[:_SENTENCE_CHARS].rsplit(" ", 1)[0] + "…"


_HEADING = re.compile(r"\s{0,3}#{1,6}\s+(.*?)[\s#]*")
_ITEM = re.compile(r"\s*(?:[-*+]|\d{1,3}[.)])\s+(.*)")
_QUOTED_LINE = re.compile(r"\s*>\s?(.*)")
_RULE = re.compile(r"\s*(?:(?:[-*_]\s*){3,}|```.*|\|?(?:\s*:?-{3,}:?\s*\|?)+)")
_MARKS = (
    (re.compile(r"!\[([^\]\n]*)\]\([^)\n]*\)"), r"\1"),
    (_LINK, r"\1"),
    (re.compile(r"<(https?://[^>\s]+)>"), r"\1"),
    (re.compile(r"`([^`\n]+)`"), r"\1"),
    (re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*"), r"\1"),
    (re.compile(r"(?<!\w)__(?=\S)(.+?)(?<=\S)__(?!\w)"), r"\1"),
    (re.compile(r"\*(?=\S)(.+?)(?<=\S)\*"), r"\1"),
    (re.compile(r"(?<!\w)_(?=\S)(.+?)(?<=\S)_(?!\w)"), r"\1"),
    (re.compile(r"~~(.+?)~~"), r"\1"),
)


def _plain(text: str) -> str:
    """Markdown as its plain words on one line: a heading ends in a colon, list items and table
    rows (cells joined by commas) in semicolons, and emphasis, code, links and rules go."""
    lines = [(said, joiner) for said, joiner in map(_line, text.splitlines()) if said]
    text = " ".join(
        said if index == len(lines) - 1 or said[-1] in ".!?:;,…—-" else said + joiner.strip()
        for index, (said, joiner) in enumerate(lines)
    )
    for mark, words in _MARKS:
        text = mark.sub(words, text)
    return text


def _line(line: str) -> tuple[str, str]:
    """A Markdown line's words and what joins it to the next."""
    if _RULE.fullmatch(line):
        return "", ""
    if heading := _HEADING.fullmatch(line):
        return heading.group(1).strip(), ":"
    if line.strip().startswith("|"):
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        return ", ".join(cell for cell in cells if cell), ";"
    if item := _ITEM.fullmatch(line):
        return item.group(1).strip(), ";"
    if quoted := _QUOTED_LINE.fullmatch(line):
        return quoted.group(1).strip(), " "
    return line.strip(), " "


def unspoken(text: str) -> str | None:
    """The first id, field name, Rolodex path or word only the engine uses ("the card's own
    payload", live 2026-11-07) in words the user reads, if any."""
    found = _UNSPOKEN.search(text) or _ENGINE_WORDS.search(text)
    return found.group(0) if found else None


_ENGINE_WORDS = re.compile(r"\b(?:payloads?|card kinds?)\b", re.IGNORECASE)
# An amount in cents as research may write it from a record's `amount_cents`, and the money it
# gives in brackets after it, if any ("4,000,000 cents (40,000 USD)").
_CENTS = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s+cents\b(?:\s*\(([^()]*\d[^()]*)\))?")
# An amount written with its code in a currency the app shows by its sign ("22,500 USD").
_CODED = re.compile(rf"(?<![\w.,$€£])(\d[\d,]*(?:\.\d+)?)\s+({'|'.join(_SIGNS)})\b")


@_SAID_AGAIN
def said_to_you(words: str, currency: str | None) -> str:
    """Words written for How? as the user reads them: said to them, as Atlas shows a memory
    ("the user's business" reads "your business", `addressing.as_you`), and money as the app
    shows it, in cents as the figure's `currency` ("4,000,000 cents (40,000 USD)" reads
    "$40,000", "22,500 USD" "$22,500"; live 2026-11-07 How? said "the user" and "4,000,000
    cents")."""

    def from_cents(cents: re.Match[str]) -> str:
        if currency is None:
            return (cents.group(2) or cents.group(0)).strip()
        return money_words(Decimal(cents.group(1).replace(",", "")) / 100, currency)

    def signed(coded: re.Match[str]) -> str:
        return money_words(Decimal(coded.group(1).replace(",", "")), coded.group(2))

    return as_you(_CODED.sub(signed, _CENTS.sub(from_cents, words)))
