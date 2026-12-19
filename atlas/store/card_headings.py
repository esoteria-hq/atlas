"""A card's heading as Atlas wrote it, checked before it is kept
(docs/adr/2026-10-14-card-headings-are-written-by-atlas-and-checked.md)."""

import bisect
import csv
import functools
import io
import itertools
import json
import logging
import math
import re
from typing import Any, NamedTuple, cast

logger = logging.getLogger(__name__)

MOST_CHARS = 70

_MARKS = re.compile(r"[*`]+|^\s*(?:#{1,6}|>)\s+")
_DASH = re.compile(r"\s*[—–]\s*")
_ADDRESS = re.compile(r"\S+@\S+\.\w+|https?://|www\.|\b[0-9a-f]{16,}\b", re.IGNORECASE)
_ATLAS_ADVERB = r"(?:just|already|still|also|never|now|recently|automatically)\s+"
_ATLAS_ACTION = (
    r"noticed|notices|checked|found|finds|prepared|prepares|drafted|flagged|reviewed"
    r"|updated|sent|sends|saved|saves|created|creates|recommended|recommends|suggested|suggests"
    r"|wanted|wants|needed|needs|stopped|spotted|caught|saw|discovered|identified|tracked"
    r"|scheduled|booked|replied|emailed|messaged|followed|asked|reminded|warned|alerted"
    r"|reported|summarized|summarised|gathered|pulled|fetched|wrote|completed|finished"
    r"|paused|resumed|skipped|retried|waited|waiting"
    r"|couldn't|could|can't|cannot|can|won't|will|wouldn't|would|shouldn't|should"
    r"|didn't|did|doesn't|does|isn't|is|wasn't|was|hasn't|has|hadn't|had"
)
_ATLAS_META = (
    r"reminders?|alerts?|updates?|summar(?:y|ies)|reports?|checks?|briefs?|briefings?"
    r"|runs?|tasks?|rounds?|wake[- ]?ups?|notifications?|digests?|recaps?"
)
_ATLAS_POSSESSIVE_META = (
    rf"{_ATLAS_META}|notes?|drafts?|estimates?|recommendations?|suggestions?|findings?"
    r"|not|been|waiting|checking|looking|working|stuck|blocked"
    r"|noticed|checked|found|prepared|drafted|flagged|reviewed|updated|sent|saved|created"
    r"|recommended|suggested|stopped"
)
# Refuse Atlas as the agent subject or meta-machinery ("Atlas noticed...", "Atlas check",
# "Atlas's summary", bare "Atlas"/"Atlas:"), while keeping products or projects named Atlas.
_ATLAS_SUBJECT = re.compile(
    r"^\s*atlas(?:"
    r"\s*(?:$|:)"
    r"|'(?:ll|d)\b"
    rf"|\s+(?:(?:{_ATLAS_ADVERB})?(?:{_ATLAS_ACTION})|(?:{_ATLAS_META}))(?![\w-])"
    rf"|'s?\s+(?:{_ATLAS_POSSESSIVE_META})(?![\w-])"
    r")",
    re.IGNORECASE,
)
_MACHINE = re.compile(
    r"\b(?:detected|generated|processed|pending|reminder|notification|fyi|approval|approve)\b",
    re.IGNORECASE,
)
_SCALE_WORD = r"(?i:thousand|million|billion|mn|bn)\b"
_DOLLARS = re.compile(
    r"\$[^\S\n]?(?P<digits>\d[\d,]*(?:\.\d+)?)"
    rf"(?:[^\S\n]?(?P<scale>{_SCALE_WORD}|[kKmMbB]\b))?\b"
)
_FIGURE = re.compile(
    r"(?P<sign>\$[^\S\n]?|\bUSD[^\S\n]?)?(?<![\w.])(?<![^\"]:)"
    r"(?P<digits>\d+(?:,\d{3})*(?:\.\d+)?)"
    rf"[^\S\n]?(?P<scale>[kKmMbB](?![a-zA-Z])|{_SCALE_WORD})?"
    r"(?P<word>[^\S\n]?(?i:dollars|usd)\b)?(?![\w:])"
)
# ISO 4217 list one's currency codes as of 2025 but the US dollar's, keeping a few withdrawn
# ones older records still carry (HRK, ZWL), and RMB, the renminbi's common abbreviation.
_CODE_LIST = (
    r"AED|AFN|ALL|AMD|ANG|AOA|ARS|AUD|AWG|AZN|BAM|BBD|BDT|BGN|BHD|BIF|BMD|BND|BOB|BOV|BRL|BSD"
    r"|BTN|BWP|BYN|BZD|CAD|CDF|CHE|CHF|CHW|CLF|CLP|CNY|COP|COU|CRC|CUC|CUP|CVE|CZK|DJF|DKK|DOP"
    r"|DZD|EGP|ERN|ETB|EUR|FJD|FKP|GBP|GEL|GHS|GIP|GMD|GNF|GTQ|GYD|HKD|HNL|HRK|HTG|HUF|IDR|ILS"
    r"|INR|IQD|IRR|ISK|JMD|JOD|JPY|KES|KGS|KHR|KMF|KPW|KRW|KWD|KYD|KZT|LAK|LBP|LKR|LRD|LSL|LYD"
    r"|MAD|MDL|MGA|MKD|MMK|MNT|MOP|MRU|MUR|MVR|MWK|MXN|MXV|MYR|MZN|NAD|NGN|NIO|NOK|NPR|NZD|OMR"
    r"|PAB|PEN|PGK|PHP|PKR|PLN|PYG|QAR|RMB|RON|RSD|RUB|RWF|SAR|SBD|SCR|SDG|SEK|SGD|SHP|SLE|SLL"
    r"|SOS|SRD|SSP|STN|SVC|SYP|SZL|THB|TJS|TMT|TND|TOP|TRY|TTD|TWD|TZS|UAH|UGX|UYI|UYU|UYW|UZS"
    r"|VED|VES|VND|VUV|WST|XAF|XCD|XCG|XOF|XPF|YER|ZAR|ZMW|ZWG|ZWL"
)
_CODES = frozenset(_CODE_LIST.split("|"))
_CURRENCY_BEFORE = re.compile(r"(?:[€£¥₹₩₽₺₪₫฿₦₱₴]|(?<![A-Za-z])(?P<code>[A-Z]{3}))[^\S\n]?\Z")
_CURRENCY_AFTER = re.compile(
    r"[^\S\n]?(?:[€£¥₹₩₽₺₪₫฿₦₱₴]|(?i:euros?|pounds?|sterling|yen|rupees?|francs?|yuan)\b"
    r"|(?P<code>[A-Z]{3})\b)"
)
_DOLLARS_ELSEWHERE = re.compile(
    r"(?<![A-Za-z])(?:C|CA|A|AU|NZ|HK|S|SG|NT|TW|MX|Mex|R|Z|J|TT|BZ|EC|FJ|N|B|BD|Bds|RD|CI|WS|T|SI"
    r"|G|L|SR|AR|CL|CO|Col|UY)\Z"
)
_SCALE = {
    **dict.fromkeys(("k", "thousand"), 1_000),
    **dict.fromkeys(("m", "million", "mn"), 1_000_000),
    **dict.fromkeys(("b", "billion", "bn"), 1_000_000_000),
}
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
    r"|income|payment|pipeline|price|profit|quote|refund|renewal|revenue|salary|sales|spend"
    r"|subtotal|total|usd|value|expenses?|bookings?"
)
_LABEL = re.compile(
    rf"(?<![a-z0-9])(?:{_MONEY})s?(?![a-z])"
    r"(?:[a-z0-9_ ()$]*?\\?[\"']?[^\S\n]*[:=|\t][^\S\n]*\n?"
    r"|[a-z_ ()]*?[^\S\n]*(?:[-—–]|\b(?:is|of|was|were|now)\b))"
    r"[^\S\n]*\\?[\"']?(?:(?:~|about|approx\.?|approximately|around|roughly)[^\S\n]*)?\Z",
    re.IGNORECASE,
)
_CURRENCY_TAG = (
    r"(?:[(\[][^\S\n]*(?P<bracketed>[A-Za-z]{3})[^\S\n]*[)\]]"
    rf"|(?<![A-Za-z])(?i:{_MONEY})s?(?:_(?P<joined>[A-Za-z]{{3}})|[^\S\n](?P<spaced>[A-Z]{{3}})))"
)
_CURRENCY_LABEL = re.compile(
    _CURRENCY_TAG + r"[^\S\n]*\\?[\"']?[^\S\n]*[:=][^\S\n]*\\?[\"']?[^\S\n]*\Z"
)
_CURRENCY_HEADER = re.compile(_CURRENCY_TAG + r"[^\S\n]*\Z")
_NOT_MONEY_WORDS = (
    r"(?<![a-z])(?<!per )(?<!per_)(?:years?|dates?|days?|ids?|numbers?|no|count|headcount|names?"
    r"|stage|qty|quantity|seats?|units?|cents|minor|percent|pct|versions?|codes?|zip|phone|time"
    r"|center|users?|members?|employees|people|contacts|customers|records|results|rows|emails"
    r"|messages|followers|subscribers|(?<!deal )(?<!deal_)sizes?)(?![a-z])"
)
_NOT_MONEY = re.compile(_NOT_MONEY_WORDS, re.IGNORECASE)
_COUNT_LABEL = re.compile(
    _NOT_MONEY_WORDS + r"[^\S\n]*\\?[\"']?[^\S\n]*[:=][^\S\n]*\\?[\"']?[^\S\n]*\Z", re.IGNORECASE
)
_MONEY_FOR_A_COUNT = re.compile(
    rf"[^\S\n]*\W*(?:{_MONEY}|paid|spent|charged|priced)s?(?:(?:[^\S\n]|_)+(?!{_NOT_MONEY_WORDS})[a-z]+)*?"
    r"(?:[^\S\n]|_)+(?:for|from|over|this|last|next|in|per|during|across|since|by)(?![a-z])",
    re.IGNORECASE,
)
_PRICED = re.compile(
    r"(?<![a-z])(?:costs?|costing|priced at|worth|paid|pays|owes?|owed|charged|spent|totals"
    r"|totall?ing|comes to|came (?:in at|to)|pay|paying|invoiced?(?: at| for| of)|quoted(?: at)?"
    r"|deal (?:is|was))"
    r"[^\S\n]+\Z",
    re.IGNORECASE,
)
_MONEY_BEFORE = re.compile(
    rf"(?<![a-z0-9])(?:{_MONEY})s?(?:[^\S\n]+(?:due|owed|outstanding|remaining))?[^\S\n]+\Z",
    re.IGNORECASE,
)
_MONEY_AFTER = re.compile(
    r"[^\S\n]+(?:in[^\S\n]+)?(?:arr|mrr|acv|tcv|revenue|budget)(?![a-z])"
    r"|[^\S\n]*/[^\S\n]*(?:yr|year|mo|month|seat|user)(?![a-z])"
    r"|[^\S\n]+(?:per|a)[^\S\n]+(?:year|month|seat|user)(?![a-z])",
    re.I,
)
_YEAR_ENDS = re.compile(
    r"[^\S\n]*(?:[\r\n.,;)|\"'}\]/]|\Z)|[^\S\n]+(?:per|a|an|each|every|annually|monthly|yearly"
    r"|quarterly|upfront|flat)(?![a-z])",
    re.IGNORECASE,
)
_COUNTED = re.compile(
    r"(?i:[^\S\n]+(?:seats?|users?|licen[cs]es?|employees|people|members|followers|subscribers"
    r"|customers|contacts|leads|emails|messages|views|visits|downloads|installs|signups|orders"
    r"|tickets|units|items|rows|records|calls|meetings|hours|minutes|days|weeks|months|years"
    r"|miles|words|pages)(?![a-z]))"
    r"|(?:[^\S\n]+[A-Z][a-z]+){1,3}[^\S\n]+(?:St|Street|Ave|Avenue|Rd|Road|Dr|Drive|Blvd|Boulevard"
    r"|Way|Ln|Lane|Pkwy|Parkway|Ct|Court|Pl|Place|Plaza|Hwy|Highway)\b",
)
_LABEL_REACH = 30
_WORD = re.compile(r"[A-Za-z]{2}")
_MONEY_HEADER = re.compile(
    r"(?<![a-z0-9])(?:sales|expenses?|debits?|credits?|bookings?|contract|quotes?)(?![a-z]).*\Z",
    re.IGNORECASE,
)
_SIGNED = re.compile(r"\$|usd", re.IGNORECASE)
_THREE_DIGITS = re.compile(r"\d{3}(?!\d)")
_CELL_NUMBER = re.compile(r"\(?-?\$?\s?\d[\d,]*(?:\.\d+)?\s?[kKmMbB]?\)?(?:\s?usd)?", re.I)
_JSON = json.JSONDecoder()
_JSON_LINE = re.compile(r"\s*(?=[\[{])")
_CLOSER = {"{": "}", "[": "]"}
_OPENS = {"{": re.compile(r'\s*["}]'), "[": re.compile(r'\s*[\[\]{"\d\-tfn]')}
_MOST_FAILED_READS = 32
_JSON_STARTS = ("{", "[", '"')
_MEMBER = re.compile(r'\s*"((?:[^"\\]|\\.)*)"\s*:\s*(?=["\d-])')
_CUT_JSON = re.compile(r"\{[^\S\n]*\"|\[[^\S\n]*[\[{\"]")
_ESCAPE = re.compile(r"\\(?:u([0-9a-fA-F]{4})|(.))", re.DOTALL)
_ESCAPED = {"n": "\n", "r": "\r", "t": "\t", "b": " ", "f": " "}
_MOST_CENTS = 10**15
_DECIMAL = re.compile(r"-?\d{1,15}(?:\.\d+)?")
_CURRENCY = (
    "currency",
    "currency_code",
    "currencyCode",
    "CurrencyIsoCode",
    "CurrencyCode",
    "CurrencyRef",
    "deal_currency_code",
)
_CENTS_OBJECTS = frozenset(
    {
        "application_fee",
        "balance",
        "balance_transaction",
        "charge",
        "checkout.session",
        "coupon",
        "credit_note",
        "credit_note_line_item",
        "customer",
        "customer_balance_transaction",
        "dispute",
        "event",
        "invoice",
        "invoiceitem",
        "line_item",
        "payment_intent",
        "payment_link",
        "payout",
        "plan",
        "price",
        "promotion_code",
        "quote",
        "refund",
        "subscription",
        "subscription_item",
        "subscription_schedule",
        "topup",
        "transfer",
        "transfer_reversal",
    }
)
_RESULTS = ("results", "data", "records")
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_PAIR = {"name", "label", "value", "id", "type"}
_GLUED_MONEY = re.compile(
    r"([a-z]{2,}?)(amount|balance|budget|commission|cost|deposit|discount|income|payment|price"
    r"|profit|refund|revenue|salary|spend|subtotal|total|value)s?"
)
_GLUED_NOT_MONEY = re.compile(
    r"number|count|qty|quantity|cents|minor|percent|pct|phone|zip|version"
)


Source = str | tuple[str, ...]
"""Everything a card came from as words, where a dollar figure it names must be written: one
text, or several read apart (a card's own words and the chat it was made in, which every card of
a call shares and is laid out once)."""


def source_of(summary: str, payload: object, chat: str) -> Source:
    """What a card came from: its summary, the words in its payload (never its numbers, which
    may be cents, credits or counts), and the chat it was made in."""
    return "\n".join([summary, *_words(payload)]), chat


def other_money(payload: object) -> bool:
    for value in _values(payload):
        if isinstance(value, dict):
            currency = cast(dict[str, Any], value).get("currency")
            if isinstance(currency, str) and currency.strip().upper() not in ("", "USD"):
                return True
    return False


def _words(payload: object) -> list[str]:
    return [value for value in _values(payload) if isinstance(value, str)]


def _values(payload: object) -> list[object]:
    found: list[object] = []
    waiting = [payload]
    while waiting:
        value = waiting.pop()
        found.append(value)
        if isinstance(value, dict):
            waiting += reversed(cast(dict[str, Any], value).values())
        elif isinstance(value, list):
            waiting += reversed(cast(list[Any], value))
    return found


def checked(heading: object, source: Source, *, other_currency: bool = False) -> str | None:
    """`heading` tidied for the card, or None when it can't be kept. `source` is everything the
    card came from as words (`source_of`), where any dollar figure the heading names must be
    written; `other_currency` refuses any dollar figure, the card's money being in another."""
    try:
        return _checked(heading, source, other_currency)
    except Exception:
        logger.exception("A card's heading couldn't be checked, so it is refused")
        return None


def _checked(heading: object, source: Source, other_currency: bool) -> str | None:
    if not isinstance(heading, str):
        return None
    line = " ".join(_DASH.sub(", ", _MARKS.sub("", heading)).split())
    line = line.replace("’", "'").replace("“", '"').replace("”", '"')
    line = line.rstrip(".!?;:, ").strip()
    if not line or _ADDRESS.search(line) or _ATLAS_SUBJECT.match(line) or _MACHINE.search(line):
        return None
    if other_currency and _DOLLARS.search(line):
        return None
    if unwritten_dollars(line, source):
        return None
    if len(line) > MOST_CHARS:
        return None
    return line[:1].upper() + line[1:]


def unwritten_dollars(text: str, source: Source) -> list[str]:
    """Each dollar figure `text` names, as written, that `source` writes nowhere as money.

    A number in `source` is money only with a sign of it: $ or USD, a k/m/b scale, grouping
    commas, a money label or price word before it ("Budget:", "the quote is", "paying"), a money
    word after it ("48000 ARR"), or a money column or row of a sheet. A bare number never is,
    because what a card comes from is full of ZIP codes, phone, order and ticket numbers, years
    and counts that read like amounts, and the model will pick one up as a deal's worth. A
    count's number never is, grouped or scaled ("Seats: 48,000", a sheet's headcount column), nor
    one in another currency ("€48,000"). JSON is read field by field, a key being its value's
    label, so a count beside a list, a Notion property's type or Stripe's cents reads as what it
    is; nested past any depth, as text. A source it can't read refuses every figure."""
    named = [(found.group(0), _amount(found)) for found in _DOLLARS.finditer(text)]
    if not named:
        return []
    try:
        written = _figures(source, [amount for _, amount in named])
    except Exception:
        logger.exception("A card's sources couldn't be read for money, so its figures are refused")
        return [said for said, _ in named]
    written.sort()
    return [said for said, amount in named if not _written(amount, written)]


def _amount(found: re.Match[str]) -> tuple[float, float]:
    digits = found.group("digits").replace(",", "")
    scale = (found.group("scale") or "").lower()
    value = float(digits) * _SCALE.get(scale, 1)
    decimals = len(digits.partition(".")[2])
    step = _SCALE.get(scale, 1) / 10**decimals
    return value, step / 2 if scale else 0.5


def _figures(source: Source, named: list[tuple[float, float]]) -> list[float]:
    parts = (source,) if isinstance(source, str) else source
    spans = _Spans(named)
    return [figure for part in parts for figure in _figures_in(part, spans)]


class _Spans:
    """The values a card's figures cover, each its amount give or take its rounding, sorted so a
    source's number is looked up once instead of against every figure."""

    def __init__(self, named: list[tuple[float, float]]) -> None:
        spans = sorted(
            (value - slack, value + slack) for value, slack in named if math.isfinite(value)
        )
        self._lows = [low for low, _ in spans]
        self._highs = list(itertools.accumulate((high for _, high in spans), max))

    def __contains__(self, figure: float) -> bool:
        below = bisect.bisect_right(self._lows, figure)
        return below > 0 and self._highs[below - 1] >= figure


def _figures_in(source: str, spans: _Spans) -> list[float]:
    text, cells = _read(source)
    figures = [cell for cell in cells if cell in spans]
    written: set[float] = set()
    for found in _FIGURE.finditer(text):
        value = _amount(found)[0]
        if value in cells or value in written or value not in spans:
            continue
        sign = found.group("sign") or found.group("word")
        money = sign or found.group("scale")
        digits = found.start("digits")
        grouped = "," in found.group("digits") and (digits == 0 or text[digits - 1] != ",")
        if not (money or grouped or value >= 1000):
            continue
        reach = max(0, found.start() - _LABEL_REACH)
        if _in_another_currency(found, text, reach):
            continue
        if not sign and (_COUNTED.match(text, found.end()) or _count_in_label(found, text)):
            continue
        if money or grouped or _labelled(found, text):
            figures.append(value)
            written.add(value)
    return figures


def _count_in_label(found: re.Match[str], text: str) -> bool | None:
    """Whether a count word labelling the figure counts it (True), or is named by a money label
    before it, as "Price for 10 users:" is (False); None with no count word."""
    start = found.start()
    count = _COUNT_LABEL.search(text, max(0, start - _LABEL_REACH), start)
    if not count:
        return None
    reach = max(0, start - 2 * _LABEL_REACH)
    label = max(text.rfind(mark, reach, count.start()) + 1 for mark in "\n:=|\t")
    return not _MONEY_FOR_A_COUNT.match(text, max(label, reach), count.start())


def _code(written: re.Match[str] | None) -> bool:
    return bool(written) and (not written["code"] or written["code"] in _CODES)


def _tagged(tag: re.Match[str] | None) -> bool:
    return bool(tag) and (tag["bracketed"] or tag["joined"] or tag["spaced"]).upper() in _CODES


def _in_another_currency(found: re.Match[str], text: str, reach: int) -> bool:
    start = found.start()
    return bool(
        _code(_CURRENCY_BEFORE.search(text, reach, start))
        or _tagged(_CURRENCY_LABEL.search(text, reach, start))
        or _code(_CURRENCY_AFTER.match(text, found.end()))
        or (
            (found.group("sign") or "").startswith("$")
            and _DOLLARS_ELSEWHERE.search(text, reach, start)
        )
    )


@functools.lru_cache(maxsize=2)
def _read(source: str) -> tuple[str, set[float]]:
    read, cells = _sheet(_json_laid_out(source))
    text = _YEAR_SPAN.sub(" ", _ID.sub(" ", _DATE.sub(" ", _WEB.sub(" ", read)))).replace("*", " ")
    return text, cells


def _labelled(found: re.Match[str], text: str) -> bool:
    start, end = found.start(), found.end()
    reach = max(0, start - _LABEL_REACH)
    if not _WORD.search(text, reach, start):
        return not _YEAR_OR_TIME.fullmatch(found.group("digits")) and bool(
            _MONEY_AFTER.match(text, end)
        )
    label = _LABEL.search(text, reach, start)
    if label and _NOT_MONEY.search(label.group(0)):
        label = None
    if not _YEAR_OR_TIME.fullmatch(found.group("digits")):
        return bool(
            label
            or _count_in_label(found, text) is False
            or _PRICED.search(text, reach, start)
            or _MONEY_BEFORE.search(text, reach, start)
            or _MONEY_AFTER.match(text, end)
        )
    labelled = (label and "\n" not in label.group(0)) or _PRICED.search(text, reach, start)
    return bool(labelled) and bool(_YEAR_ENDS.match(text, end))


def _json_laid_out(text: str) -> str:
    lines: list[str] = []
    at, tried_to, decoded_to, failed = 0, 0, 0, 0
    for line in text.split("\n"):
        begin, at = at, at + len(line) + 1
        if begin < decoded_to:
            continue
        opener = line.strip()
        if opener not in _CLOSER:
            lines.append(_json_line_laid_out(line) if opener[:1] in _JSON_STARTS else line)
            continue
        begin += line.index(opener)
        if (
            begin >= tried_to
            and failed < _MOST_FAILED_READS
            and _OPENS[opener].match(text, begin + 1)
        ):
            try:
                value, end = _JSON.raw_decode(text, begin)
            except RecursionError:
                tried_to = len(text)
            except ValueError as error:
                tried_to = getattr(error, "pos", begin + 1)
                failed += 1
            else:
                decoded_to = (text.find("\n", end) + 1) or len(text) + 1
                lines += [*_laid_out(value), text[end : decoded_to - 1]]
                continue
        lines.append(line)
    return "\n".join(lines)


def _json_line_laid_out(line: str) -> str:
    if member := _MEMBER.match(line):
        try:
            return "\n".join(_laid_out(json.loads("{" + line.strip().rstrip(",") + "}")))
        except (ValueError, RecursionError):
            key, value = member.group(1), line[member.end() :].lstrip('"')
            return _ESCAPE.sub(_unescaped, f"{key}: {value}")
    start = _JSON_LINE.match(line)
    if not start:
        return line
    if _CLOSER[line[start.end()]] in line:
        try:
            value, end = _JSON.raw_decode(line, start.end())
        except (ValueError, RecursionError):
            pass
        else:
            return "\n".join([*_laid_out(value), line[end:]])
    return _ESCAPE.sub(_unescaped, line) if _CUT_JSON.match(line, start.end()) else line


def _unescaped(escape: re.Match[str]) -> str:
    code, char = escape.groups()
    return chr(int(code, 16)) if code else _ESCAPED.get(char, char)


class _Money(NamedTuple):
    """How a JSON object writes its money: in cents (Stripe, Chargebee, Square), and in which
    currency. Nested values inherit both, as Stripe's balance, events and line items do."""

    cents: bool = False
    currency: str = ""


def _laid_out(value: object) -> list[str]:
    lines: list[str] = []
    waiting: list[tuple[object, str, bool, _Money]] = [(value, "", False, _Money())]
    while waiting:
        item, key, in_rows, money = waiting.pop()
        if isinstance(item, dict):
            named = cast(dict[str, Any], item)
            money = _money_of(named, key, money)
            fields = _fields(named, key, money)
            waiting += [(field, name, False, money) for name, field in reversed(fields)]
        elif isinstance(item, list):
            items = cast(list[Any], item)
            if in_rows and all(isinstance(cell, str | int | float) for cell in items):
                lines.append("\t".join(str(cell) for cell in items if not isinstance(cell, bool)))
            else:
                waiting += [(cell, key, True, money) for cell in reversed(items)]
        elif isinstance(item, str):
            words = _json_laid_out(item)
            lines.append(f"{key}:\n{words}" if key and "\n" in words else _named(key, words))
        elif isinstance(item, int | float) and not isinstance(item, bool):
            lines.append(_named(key, str(item)))
    return lines


def _money_of(named: dict[str, Any], key: str, around: _Money) -> _Money:
    kind = named.get("object")
    codes: list[object] = [named.get(name) for name in _CURRENCY]
    written = [
        cast(dict[str, Any], code).get("value") if isinstance(code, dict) else code
        for code in codes
    ]
    currency = next((code for code in written if isinstance(code, str)), around.currency)
    cents = (
        around.cents
        or (
            isinstance(kind, str)
            and (
                kind in _CENTS_OBJECTS
                or isinstance(named.get("livemode"), bool)
                or "currency_code" in named
            )
        )
        or (key.endswith("money") and "amount" in named and named.keys() <= {"amount", "currency"})
    )
    return _Money(cents, currency.strip().upper())


def _fields(named: dict[str, Any], key: str, money: _Money) -> list[tuple[str, object]]:
    kind, name = named.get("type"), named.get("name", named.get("label"))
    if key and isinstance(written := named.get("plain_text"), str):
        return [(key, written)]
    if key and isinstance(kind, str) and kind != "type" and kind in named:
        return [(key, named[kind])]
    paired = named.get("value")
    if isinstance(paired, str | int | float) and named.keys() <= _PAIR:
        return [(name if isinstance(name, str) else "", paired)]
    listed = (
        not money.cents
        and any(isinstance(named.get(name), list) for name in _RESULTS)
        and not any(name in named for name in _CURRENCY)
    )
    fields: list[tuple[str, object]] = []
    for name, field in named.items():
        words = "total count" if listed and name == "total" else _key_words(name)
        if (money.cents or money.currency not in ("", "USD")) and _names_money(words):
            field = _as_written(field, name, money)
        fields.append((words, field))
    return fields


def _as_written(field: object, name: str, money: _Money) -> object:
    if isinstance(field, bool) or not isinstance(field, int | float | str):
        return field
    if isinstance(field, str):
        if not _DECIMAL.fullmatch(field):
            return field
        cents = money.cents and name.endswith("_decimal")
        if not cents and money.currency in ("", "USD"):
            return field
        amount: float = float(field) / 100 if cents else float(field)
    elif money.cents and type(field) is int:
        if abs(field) >= _MOST_CENTS:
            return field
        amount = field / 100
    else:
        amount = field
    if money.currency == "USD" and money.cents:
        return f"${amount:,.2f}"
    return f"{money.currency} {amount}" if money.currency not in ("", "USD") else amount


def _key_words(name: str) -> str:
    glued = _GLUED_MONEY.fullmatch(name)
    if glued and not _GLUED_NOT_MONEY.search(glued.group(1)):
        return " ".join(glued.groups())
    return _CAMEL.sub(" ", name)


def _named(key: str, value: str) -> str:
    return f"{key}: {value}" if key else value


def _sheet(text: str) -> tuple[str, set[float]]:
    """`text` with the numbers in a sheet's other columns left out, so a headcount never vouches,
    and the amounts in its money columns and rows."""
    amounts: set[float] = set()
    lines: list[str] = []
    money: list[bool] = []
    for line in text.split("\n"):
        between, cells = _cells(line)
        if len(cells) < 2:
            money = money if not line.strip() else []
        elif not any(_CELL_NUMBER.fullmatch(cell) for cell in cells):
            named = [_names_money(cell) for cell in cells]
            priced = any(named) or any(_tagged(_CURRENCY_HEADER.search(cell)) for cell in cells)
            money = named if priced else money
        else:
            by_row = _names_money(cells[0])
            kept = [
                (by_row and column > 0) or (column < len(money) and money[column])
                for column in range(len(cells))
            ]
            amounts.update(
                _amount(found)[0]
                for cell, counts in zip(cells, kept, strict=True)
                if counts and _CELL_NUMBER.fullmatch(cell) and (found := _FIGURE.search(cell))
            )
            if money and not by_row and not (between == "," and _cut_figure(cells)):
                line = _without_counts(between, cells, kept, line)
        lines.append(line)
    return "\n".join(lines), amounts


def _without_counts(between: str, cells: list[str], kept: list[bool], line: str) -> str:
    left = [
        "" if not counts and _CELL_NUMBER.fullmatch(cell) and not _SIGNED.search(cell) else cell
        for cell, counts in zip(cells, kept, strict=True)
    ]
    if left == cells:
        return line
    if between != ",":
        return f" {between} ".join(left) if between == "|" else between.join(left)
    written = io.StringIO()
    csv.writer(written, lineterminator="").writerow(left)
    return written.getvalue()


def _cut_figure(cells: list[str]) -> bool:
    return any(
        before[-1:].isdigit() and _THREE_DIGITS.match(after)
        for before, after in itertools.pairwise(cells)
    )


def _cells(line: str) -> tuple[str, list[str]]:
    row = line.strip()
    if "|" in row:
        return "|", [cell.strip() for cell in row.strip("|").split("|")]
    if "\t" in row:
        return "\t", [cell.strip() for cell in row.split("\t")]
    if "," not in row:
        return ",", []
    try:
        return ",", [cell.strip() for cell in next(csv.reader([row]))]
    except csv.Error:
        return ",", []


def _names_money(cell: str) -> bool:
    if len(cell) > _LABEL_REACH:
        return False
    label = _LABEL.search(cell + ":") or _MONEY_HEADER.search(cell)
    return (
        bool(label)
        and not _NOT_MONEY.search(label.group(0))
        and not _tagged(_CURRENCY_HEADER.search(cell))
    )


def _written(named: tuple[float, float], figures: list[float]) -> bool:
    value, slack = named
    at = bisect.bisect_left(figures, value - slack)
    return math.isfinite(value) and at < len(figures) and figures[at] <= value + slack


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
    "custom_mcp.changed": "A change in {app}",
    "declared.changed": "A change in {app}",
    "device.file": "A file changed on your Mac",
    "device.glances": "Activity on your Mac",
    "device.imessage": "A new iMessage",
    "device.note": "A note changed on your Mac",
    "device.obsidian": "An Obsidian note changed",
    "device.ready": "Your Mac is connected",
    "github.event": "Activity in GitHub",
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
    "pagerduty.incident": "An incident changed in PagerDuty",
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
