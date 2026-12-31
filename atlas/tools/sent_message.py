"""A SendToUser call read as the message the user sees, or as the question its widget asks
(docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).

See docs/adr/2026-11-02-a-question-goes-last-and-ends-the-turn.md and
docs/adr/2026-11-07-info-cards-show-by-id.md."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, Literal, cast
from urllib.parse import unquote

from atlas.store.published_files import normal_path
from atlas.store.question_steps import WIDGET, Question, read_widget
from atlas.tools.toolsets import SENT_UNFINISHED

STORYBOARD_SENT = "storyboard"
JOBS_SHOWN = "coding_jobs"
MAC_PATHS = "mac_paths"


def ends_turn(arguments: Mapping[str, Any], result: Mapping[str, Any]) -> bool:
    """A send that worked, with `arguments` and `result`, ended the turn: one with end_turn, or a
    widget, which always does, as the user answers next. A file sent unfinished never does, as the
    user still has to hear what is left; nor does a deck's storyboard, a plan the user still has to
    be asked about."""
    return (
        SENT_UNFINISHED not in result
        and STORYBOARD_SENT not in result
        and (arguments.get("end_turn") is True or arguments.get("type") == WIDGET)
    )


type SentType = Literal["text", "attachment"]
SENT_TYPES: tuple[SentType, ...] = ("text", "attachment")

VOICE_MEMO_IS_WORDS = "voice_memo is only for type:text without images: the memo is words alone."
VOICE_CHANNEL_PREFIX = "voice:"
VOICE_CHANNEL_IS_PLAIN_TEXT = (
    "A voice:<call> channel carries plain text only: no markdown lists, images, attachments, "
    "widgets, cards, coding_jobs, or voice_memo. Send files or cards to the chat with no channel."
)

MOST_CARDS = 5
CARDS_ARE_IDS = (
    f"cards is a list of at most {MOST_CARDS} card ids from this turn's tool results, such as "
    '["AB12C"].'
)
_CARDS_ARE_WORDS_TOO = "A voice memo is words alone: send its cards in a message of their own."
MOST_JOBS = 10
JOBS_ARE_IDS = (
    f"coding_jobs is a list of at most {MOST_JOBS} coding job ids (job_id, from CodingAgent's"
    ' launch or list), such as ["job-1a2b3c"].'
)

_FILE_URL = "file://"
_WEB = ("http://", "https://")


@dataclass(frozen=True)
class SentFile:
    """A file a message carries: a cloud computer file in the spelling a published file records
    (`~/…`), or a file on the user's Mac as a Mac tool returned its path."""

    path: str
    alt: str = ""


@dataclass(frozen=True)
class SentMessage:
    """One message to the user: its Markdown words, the images shown below them, the file sent
    alone (an attachment), whether the turn ends once it is sent, and whether its words are a
    voice memo the app speaks when the user plays it (words alone, no images)."""

    type: SentType
    content: str
    images: tuple[SentFile, ...] = ()
    attachment: SentFile | None = None
    end_turn: bool = False
    voice_memo: bool = False
    cards: tuple[str, ...] = ()
    info_cards: tuple[dict[str, Any], ...] = ()
    cards_at: int | None = None
    coding_jobs: tuple[str, ...] = ()
    channel: str | None = None

    def files(self) -> tuple[SentFile, ...]:
        """Every file it carries, its images first."""
        return (*self.images, *([self.attachment] if self.attachment else []))


def as_sent(message: SentMessage, result: Mapping[str, Any]) -> SentMessage:
    """`message`, as its SendToUser call's arguments make it, as the send that worked showed it, by
    what its `result` says: with every coding job whose card it showed, and each file on the user's
    Mac by its path as the Mac spells it. Unchanged by a result that says nothing more, such as one
    stored before sends said it."""
    jobs = result.get(JOBS_SHOWN)
    if isinstance(jobs, list):
        shown = tuple(str(job_id) for job_id in cast(list[object], jobs))
        message = replace(message, coding_jobs=shown)
    spelled = result.get(MAC_PATHS)
    if not isinstance(spelled, dict):
        return message
    paths = cast(dict[str, object], spelled)

    def as_the_mac_spells(file: SentFile) -> SentFile:
        return replace(file, path=str(paths.get(file.path, file.path)))

    attachment = message.attachment
    return replace(
        message,
        images=tuple(map(as_the_mac_spells, message.images)),
        attachment=as_the_mac_spells(attachment) if attachment else None,
    )


def with_cards(message: SentMessage, cards: Sequence[dict[str, Any]]) -> SentMessage:
    """`message` written with the info cards it showed: its lead, a blank line, then each card's
    fallback line (`fallback_line`), so whatever reads its words alone reads the cards too.
    Unchanged with no cards."""
    if not cards:
        return message
    lead = message.content.strip()
    start = f"{lead}\n\n" if lead else ""
    lines = "\n\n".join(fallback_line(card) for card in cards)
    return replace(message, content=start + lines, info_cards=tuple(cards), cards_at=len(start))


_MAX_FALLBACK_SLOTS = 4
_MAX_FALLBACK_SHOWTIMES = 3
_MAX_FALLBACK_CATEGORIES = 5
_MAX_FALLBACK_HOLDINGS = 5
_ZERO_DECIMAL_CURRENCIES = frozenset(
    {
        "BIF",
        "CLP",
        "DJF",
        "GNF",
        "ISK",
        "JPY",
        "KMF",
        "KRW",
        "PYG",
        "RWF",
        "UGX",
        "VND",
        "VUV",
        "XAF",
        "XOF",
        "XPF",
    }
)
_THREE_DECIMAL_CURRENCIES = frozenset({"BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND"})
_FALLBACK_CURRENCY_SYMBOLS: dict[str, str] = {
    "USD": "$",
    "EUR": "€",
    "GBP": "£",
    "JPY": "¥",
    "KRW": "₩",
}


def _format_minor(amount_minor: int, currency: str) -> str:
    code = (currency or "USD").strip().upper()
    decimals = (
        0 if code in _ZERO_DECIMAL_CURRENCIES else (3 if code in _THREE_DECIMAL_CURRENCIES else 2)
    )
    abs_minor = abs(amount_minor)
    if decimals == 0:
        formatted = f"{abs_minor:,}"
    else:
        whole, frac = divmod(abs_minor, 10**decimals)
        formatted = f"{whole:,}.{frac:0{decimals}d}"
    sign = "-" if amount_minor < 0 else ""
    symbol = _FALLBACK_CURRENCY_SYMBOLS.get(code)
    return f"{sign}{symbol}{formatted}" if symbol else f"{sign}{formatted} {code}"


def _mapping(value: object) -> Mapping[str, Any]:
    return cast(Mapping[str, Any], value) if isinstance(value, Mapping) else {}


def _rating_text(rating: object) -> str | None:
    if isinstance(rating, int | float) and not isinstance(rating, bool):
        return f"{rating}/5"
    return None


def _place_fallback(card: dict[str, Any]) -> tuple[object, list[object]]:
    detail = _mapping(card.get("detail"))
    location = card.get("location")
    address = detail.get("address")
    open_now = detail.get("open_now")
    open_text = "Open now" if open_now is True else ("Closed" if open_now is False else None)
    extra_address = address if location and address and address != location else None
    return card.get("name"), [
        location or address,
        _rating_text(card.get("rating")),
        card.get("price_level"),
        extra_address,
        open_text,
    ]


def _flight_fallback(card: dict[str, Any]) -> tuple[object, list[object]]:
    fare = _mapping(card.get("fare"))
    departure = card.get("departure")
    arrival = card.get("arrival")
    times = f"{departure} -> {arrival}" if departure and arrival else departure
    return card.get("route"), [
        card.get("airline"),
        times,
        card.get("price"),
        card.get("stops"),
        fare.get("summary"),
    ]


def _hotel_fallback(card: dict[str, Any]) -> tuple[object, list[object]]:
    stay = _mapping(card.get("stay"))
    total_price = stay.get("total_price")
    nights = stay.get("nights")
    if total_price and isinstance(nights, int) and not isinstance(nights, bool):
        price_text: object = f"{total_price} ({nights} night{'' if nights == 1 else 's'})"
    else:
        price_text = total_price or card.get("price")
    return card.get("name"), [
        card.get("location"),
        price_text,
        _rating_text(card.get("rating")),
        stay.get("cancellation"),
    ]


def _reservation_fallback(card: dict[str, Any]) -> tuple[object, list[object]]:
    avail = _mapping(card.get("availability"))
    party = avail.get("party_size")
    party_text: object = (
        f"Party of {party}"
        if isinstance(party, int) and not isinstance(party, bool)
        else card.get("party_size")
    )
    slots_raw = avail.get("slots")
    slots = (
        [str(s) for s in cast(list[object], slots_raw) if s] if isinstance(slots_raw, list) else []
    )
    slots_text: str | None = None
    if slots:
        shown_slots = ", ".join(slots[:_MAX_FALLBACK_SLOTS])
        more = len(slots) - _MAX_FALLBACK_SLOTS
        suffix = f" (+{more} more)" if more > 0 else ""
        platform = avail.get("platform")
        prefix = f"{platform}: " if platform else "Slots: "
        slots_text = f"{prefix}{shown_slots}{suffix}"
    return card.get("venue") or card.get("name"), [
        card.get("when"),
        card.get("location"),
        party_text,
        slots_text,
    ]


def _event_fallback(card: dict[str, Any]) -> tuple[object, list[object]]:
    showtimes_raw = card.get("showtimes")
    formatted: list[str] = []
    if isinstance(showtimes_raw, list):
        for entry in cast(list[object], showtimes_raw):
            row = _mapping(entry)
            time_label = row.get("time")
            if not time_label:
                continue
            fmt = row.get("format")
            formatted.append(f"{time_label} ({fmt})" if fmt else str(time_label))
    showtimes_text: str | None = None
    if formatted:
        head = ", ".join(formatted[:_MAX_FALLBACK_SHOWTIMES])
        more = len(formatted) - _MAX_FALLBACK_SHOWTIMES
        showtimes_text = f"{head} (+{more} more)" if more > 0 else head
    return card.get("title"), [
        card.get("venue"),
        card.get("date"),
        card.get("rating"),
        card.get("runtime"),
        showtimes_text,
    ]


def _product_fallback(card: dict[str, Any]) -> tuple[object, list[object]]:
    return card.get("name"), [card.get("price"), card.get("seller")]


def _shipment_fallback(card: dict[str, Any]) -> tuple[object, list[object]]:
    return card.get("item"), [card.get("carrier"), card.get("status")]


def _finance_spend_fallback(card: dict[str, Any]) -> tuple[object, list[object]]:
    currency = str(card.get("currency") or "USD").strip().upper()
    total_minor = card.get("total_minor")
    total_text = (
        _format_minor(total_minor, currency)
        if isinstance(total_minor, int) and not isinstance(total_minor, bool)
        else None
    )
    cats_raw = card.get("categories")
    formatted: list[str] = []
    if isinstance(cats_raw, list):
        for entry in cast(list[object], cats_raw):
            row = _mapping(entry)
            cat_name = row.get("name")
            amt = row.get("amount_minor")
            if cat_name and isinstance(amt, int) and not isinstance(amt, bool):
                formatted.append(f"{cat_name} ({_format_minor(amt, currency)})")
    cats_text: str | None = None
    if formatted:
        head = ", ".join(formatted[:_MAX_FALLBACK_CATEGORIES])
        more = len(formatted) - _MAX_FALLBACK_CATEGORIES
        cats_text = f"{head} (+{more} more)" if more > 0 else head
    return card.get("title"), [card.get("period"), total_text, cats_text]


def _portfolio_fallback(card: dict[str, Any]) -> tuple[object, list[object]]:
    currency = str(card.get("currency") or "USD").strip().upper()
    total_minor = card.get("total_minor")
    total_text = (
        _format_minor(total_minor, currency)
        if isinstance(total_minor, int) and not isinstance(total_minor, bool)
        else None
    )
    holdings_raw = card.get("holdings")
    formatted: list[str] = []
    if isinstance(holdings_raw, list):
        for entry in cast(list[object], holdings_raw):
            row = _mapping(entry)
            holding_name = row.get("name") or row.get("symbol")
            val = row.get("value_minor")
            if not (holding_name and isinstance(val, int) and not isinstance(val, bool)):
                continue
            alloc = row.get("allocation_pct")
            val_text = _format_minor(val, currency)
            if isinstance(alloc, int | float) and not isinstance(alloc, bool):
                formatted.append(f"{holding_name} ({val_text}, {alloc:.1f}%)")
            else:
                formatted.append(f"{holding_name} ({val_text})")
    holdings_text: str | None = None
    if formatted:
        head = ", ".join(formatted[:_MAX_FALLBACK_HOLDINGS])
        more = len(formatted) - _MAX_FALLBACK_HOLDINGS
        holdings_text = f"{head} (+{more} more)" if more > 0 else head
    return card.get("title"), [
        card.get("as_of"),
        total_text,
        card.get("change_label"),
        holdings_text,
    ]


def _headline_fallback(card: dict[str, Any]) -> tuple[object, list[object]]:
    return card.get("title"), [card.get("source")]


def _inbox_cleanup_fallback(card: dict[str, Any]) -> tuple[object, list[object]]:
    senders: object = card.get("senders")
    count = len(cast(list[object], senders)) if isinstance(senders, list) else 0
    return card.get("title") or "Inbox cleanup", [
        card.get("account"),
        f"{count} sender{'' if count == 1 else 's'}" if count else None,
    ]


def _weather_fallback(card: dict[str, Any]) -> tuple[object, list[object]]:
    place = str(card.get("location") or "Weather")
    region = card.get("region")
    heading = f"{place}, {region}" if region else place
    temp_c = card.get("temperature_c")
    temp_f = card.get("temperature_f")
    temp_text = (
        f"{temp_c}°C ({temp_f}°F)"
        if isinstance(temp_c, int | float) and isinstance(temp_f, int | float)
        else None
    )
    return heading, [card.get("condition"), temp_text]


_FALLBACK_BY_KIND: dict[str, Callable[[dict[str, Any]], tuple[object, list[object]]]] = {
    "product": _product_fallback,
    "shipment": _shipment_fallback,
    "place": _place_fallback,
    "flight": _flight_fallback,
    "hotel": _hotel_fallback,
    "reservation": _reservation_fallback,
    "event": _event_fallback,
    "inbox_cleanup": _inbox_cleanup_fallback,
    "finance_spend": _finance_spend_fallback,
    "portfolio": _portfolio_fallback,
    "weather": _weather_fallback,
}


def fallback_line(card: dict[str, Any]) -> str:
    """A card as one Markdown list line, a shopping line's shape
    (`- [Title](url) · $24.00 · Seller`):
    its name linked to its page when a URL is present, then what the card shows beside it."""
    formatter = _FALLBACK_BY_KIND.get(str(card.get("kind") or ""), _headline_fallback)
    name, beside = formatter(card)
    shown = " · ".join(str(part) for part in beside if part)
    url = card.get("url")
    lead = f"- [{name}]({url})" if url else f"- {name}"
    return lead + (f" · {shown}" if shown else "")


def read_sent(args: dict[str, Any]) -> SentMessage | Question | str:
    """The message a SendToUser call's arguments make, or the question its widget asks (which
    always ends the turn), or why they make neither, in words for the model."""
    kind = args.get("type", "text")
    if kind not in (*SENT_TYPES, WIDGET):
        return "type is text, attachment or widget."
    content = args.get("content", "")
    if not isinstance(content, str):
        return "content is Markdown text."
    if kind == WIDGET:
        return (
            VOICE_CHANNEL_IS_PLAIN_TEXT
            if args.get("channel") is not None
            else _widget(args, content)
        )
    channel = _channel(args.get("channel"))
    if isinstance(channel, tuple):
        return channel[0]
    end_turn = args.get("end_turn") is True
    voice_memo = args.get("voice_memo") is True
    if voice_memo and (kind != "text" or args.get("images")):
        return VOICE_MEMO_IS_WORDS
    jobs = _job_ids(args.get("coding_jobs"))
    if isinstance(jobs, str):
        return jobs
    if kind == "attachment":
        return _attachment_send(args, content, end_turn=end_turn, jobs=jobs, channel=channel)
    return _text_send(args, content, jobs=jobs, channel=channel)


def _attachment_send(
    args: dict[str, Any],
    content: str,
    *,
    end_turn: bool,
    jobs: tuple[str, ...],
    channel: str | None,
) -> SentMessage | str:
    if channel is not None:
        return VOICE_CHANNEL_IS_PLAIN_TEXT
    file = _file(args.get("url"), args.get("alt", ""))
    if isinstance(file, str):
        return file
    return SentMessage(
        "attachment", content.strip(), attachment=file, end_turn=end_turn, coding_jobs=jobs
    )


def _text_send(
    args: dict[str, Any],
    content: str,
    *,
    jobs: tuple[str, ...],
    channel: str | None,
) -> SentMessage | str:
    if not content.strip():
        return "A text message needs its words in content."
    end_turn = args.get("end_turn") is True
    voice_memo = args.get("voice_memo") is True
    images = _images(args.get("images"))
    if isinstance(images, str):
        return images
    cards = _card_ids(args.get("cards"))
    if isinstance(cards, str):
        return cards
    if (cards or jobs) and voice_memo:
        return _CARDS_ARE_WORDS_TOO
    if channel is not None and (images or cards or jobs or voice_memo):
        return VOICE_CHANNEL_IS_PLAIN_TEXT
    return SentMessage(
        "text",
        content.strip(),
        images,
        end_turn=end_turn,
        voice_memo=voice_memo,
        cards=cards,
        coding_jobs=jobs,
        channel=channel,
    )


def _channel(value: object) -> str | None | tuple[str]:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        return ("channel must be a voice:<call> address or omitted.",)
    cleaned = value.strip()
    if not cleaned.startswith(VOICE_CHANNEL_PREFIX) or len(cleaned) <= len(VOICE_CHANNEL_PREFIX):
        return ("channel must be a voice:<call> address or omitted.",)
    return cleaned


def _job_ids(value: object) -> tuple[str, ...] | str:
    if value is None:
        return ()
    if not isinstance(value, list):
        return JOBS_ARE_IDS
    ids: list[str] = []
    for item in cast(list[object], value):
        if not isinstance(item, str) or not 1 <= len(item.strip()) <= 80:
            return JOBS_ARE_IDS
        if (job_id := item.strip()) not in ids:
            ids.append(job_id)
    return tuple(ids) if len(ids) <= MOST_JOBS else JOBS_ARE_IDS


def _card_ids(value: object) -> tuple[str, ...] | str:
    if value is None:
        return ()
    if not isinstance(value, list):
        return CARDS_ARE_IDS
    ids: list[str] = []
    for item in cast(list[object], value):
        if not isinstance(item, str) or not 1 <= len(item.strip()) <= 32:
            return CARDS_ARE_IDS
        if (card_id := item.strip().upper()) not in ids:
            ids.append(card_id)
    if len(ids) > MOST_CARDS:
        return CARDS_ARE_IDS
    return tuple(ids)


def _widget(args: dict[str, Any], content: str) -> Question | str:
    if "questions" in args:
        return (
            "A widget asks one question with 1 to 6 options to tap. Send the question that "
            "matters most as its own SendToUser widget now and ask the next once the user "
            "answers; to ask for the user's own words, send the question as a text message "
            "with end_turn."
        )
    if content.strip():
        return (
            "A widget carries no content: send any words first as their own text message "
            "without end_turn, then the widget."
        )
    return read_widget(args.get("widget"))


def _images(value: object) -> tuple[SentFile, ...] | str:
    if value is None:
        return ()
    if not isinstance(value, list):
        return "images is a list of {url, alt}."
    images: list[SentFile] = []
    for item in cast(list[object], value):
        if not isinstance(item, dict):
            return "images is a list of {url, alt}."
        image = cast(dict[str, object], item)
        file = _file(image.get("url"), image.get("alt", ""))
        if isinstance(file, str):
            return file
        images.append(file)
    return tuple(images)


def _file(url: object, alt: object) -> SentFile | str:
    if not isinstance(url, str) or not url.strip():
        return "An attachment or image needs its url: a file:// URL or a Mac tool's path."
    named = url.strip()
    if named.startswith(_WEB):
        return (
            "Attach a file, not a web address: put a link to a page in content as a Markdown "
            "link, or download the file to the cloud computer and attach that."
        )
    if named.startswith(_FILE_URL):
        named = unquote(named.removeprefix(_FILE_URL))
    path = normal_path(named)
    if not path:
        return "An attachment or image needs its url: a file:// URL or a Mac tool's path."
    return SentFile(path, alt.strip() if isinstance(alt, str) else "")
