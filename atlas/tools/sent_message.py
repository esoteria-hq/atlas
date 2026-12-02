"""A SendToUser call read as the message the user sees, or as the question its widget asks: a leaf
the tool, the harness (through the registry) and a session's history share, so each reads a send
the same way (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md,
docs/adr/2026-11-02-a-question-goes-last-and-ends-the-turn.md). A text message may list the ids of
info cards a tool gave this turn (`cards`); written with its cards (`with_cards`), its words are
its lead, then each card's fallback line, as Grok Bot writes them
(docs/adr/2026-11-07-info-cards-show-by-id.md). A text message or a file sent alone may list
coding jobs by id (`coding_jobs`), Grok Bot's `cursor-agent` cards: each job's card shows under
its words, never in their place."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, Literal, cast
from urllib.parse import unquote

from atlas.store.published_files import normal_path
from atlas.store.question_steps import WIDGET, Question, read_widget
from atlas.tools.toolsets import SENT_UNFINISHED

# A send's result field: what each storyboard it sent is, so it is never taken for the deck.
STORYBOARD_SENT = "storyboard"
# A send's result field: every coding job whose card it showed, which the live message and a
# reopened chat both read (`as_sent`). Those it listed, then those a CodingAgent call in its model
# step names, then those its turn worked on (`send_to_user`), so "Running the test suite now."
# beside a reply to the job shows the job's card though it lists none (live run
# 2026-11-12-23-39-36-5395).
JOBS_SHOWN = "coding_jobs"
# A send's result field: each file on the user's Mac it attached whose path the Mac spells another
# way, by the path the call gave: `/Users/<user>/…` or `file:///Users/<user>/…` goes as the `~/…`
# the chat's file tile opens (`sent_mac_files`).
MAC_PATHS = "mac_paths"


def ends_turn(arguments: Mapping[str, Any], result: Mapping[str, Any]) -> bool:
    """A send that worked, with `arguments` and `result`, ended the turn: one with end_turn, or a
    widget, which always does, as the user answers next. A file sent unfinished never does, as the
    user still has to hear what is left; nor does a deck's storyboard, a plan the user still has
    to be asked about. The run ends on it (`send_to_user`), and words after it are no undelivered
    reply (`undelivered_reply`)."""
    return (
        SENT_UNFINISHED not in result
        and STORYBOARD_SENT not in result
        and (arguments.get("end_turn") is True or arguments.get("type") == WIDGET)
    )


# What a message is: words (with any images below them), or one file sent alone.
type SentType = Literal["text", "attachment"]
SENT_TYPES: tuple[SentType, ...] = ("text", "attachment")

# Grok Bot's rule on its voice_memo field: a memo is words alone.
VOICE_MEMO_IS_WORDS = "voice_memo is only for type:text without images: the memo is words alone."

# Grok Bot's limit (`SEND_MESSAGE_MAX_CARDS`, send-message-tool.ts).
MOST_CARDS = 5
CARDS_ARE_IDS = (
    f"cards is a list of at most {MOST_CARDS} card ids from this turn's tool results, such as "
    '["AB12C"].'
)
_CARDS_ARE_WORDS_TOO = "A voice memo is words alone: send its cards in a message of their own."
# The most coding jobs one message shows, as one card of a row each.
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
    (`~/…`), or a file on the user's Mac as a Mac tool returned its path. `alt` describes it."""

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
    # The ids of the info cards it lists, upper case, each once, in order.
    cards: tuple[str, ...] = ()
    # Once written with its cards (`with_cards`): the cards as the wire carries them, and where in
    # `content` their fallback lines start (the lead before it, the cards' lines after).
    info_cards: tuple[dict[str, Any], ...] = ()
    cards_at: int | None = None
    # The coding jobs whose cards show under it, by id, each once, in order.
    coding_jobs: tuple[str, ...] = ()

    def files(self) -> tuple[SentFile, ...]:
        """Every file it carries, its images first."""
        return (*self.images, *([self.attachment] if self.attachment else []))


def as_sent(message: SentMessage, result: Mapping[str, Any]) -> SentMessage:
    """`message`, as its SendToUser call's arguments make it, as the send that worked showed it,
    by what its `result` says: with every coding job whose card it showed, and each file on the
    user's Mac by its path as the Mac spells it. Unchanged by a result that says nothing more,
    such as one stored before sends said it."""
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
    fallback line (`fallback_line`), as Grok Bot's `buildRenderCardContent` writes a message, so
    whatever reads its words alone reads the cards too. Unchanged with no cards."""
    if not cards:
        return message
    lead = message.content.strip()
    start = f"{lead}\n\n" if lead else ""
    lines = "\n\n".join(fallback_line(card) for card in cards)
    return replace(message, content=start + lines, info_cards=tuple(cards), cards_at=len(start))


def fallback_line(card: dict[str, Any]) -> str:
    """A card as one Markdown list line, Grok Bot's shopping line's shape
    (`- [Title](url) · $24.00 · Seller`, ~/code/grok-re/system-prompt/cards/CARD-TYPES.md:187):
    its name linked to its page, then what the card shows beside it."""
    kind = card.get("kind")
    if kind == "product":
        name, beside = card.get("name"), (card.get("price"), card.get("seller"))
    elif kind == "shipment":
        name, beside = card.get("item"), (card.get("carrier"), card.get("status"))
    else:
        name, beside = card.get("title"), (card.get("source"),)
    shown = " · ".join(str(part) for part in beside if part)
    return f"- [{name}]({card.get('url')})" + (f" · {shown}" if shown else "")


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
        return _widget(args, content)
    end_turn = args.get("end_turn") is True
    voice_memo = args.get("voice_memo") is True
    if voice_memo and (kind != "text" or args.get("images")):
        return VOICE_MEMO_IS_WORDS
    jobs = _job_ids(args.get("coding_jobs"))
    if isinstance(jobs, str):
        return jobs
    if kind == "attachment":
        url, alt = args.get("url"), args.get("alt", "")
        file = _file(url, alt)
        if isinstance(file, str):
            return file
        return SentMessage(
            "attachment", content.strip(), attachment=file, end_turn=end_turn, coding_jobs=jobs
        )
    if not content.strip():
        return "A text message needs its words in content."
    images = _images(args.get("images"))
    if isinstance(images, str):
        return images
    cards = _card_ids(args.get("cards"))
    if isinstance(cards, str):
        return cards
    if (cards or jobs) and voice_memo:
        return _CARDS_ARE_WORDS_TOO
    return SentMessage(
        "text",
        content.strip(),
        images,
        end_turn=end_turn,
        voice_memo=voice_memo,
        cards=cards,
        coding_jobs=jobs,
    )


def _job_ids(value: object) -> tuple[str, ...] | str:
    """The coding job ids a text message lists, each once, in order; why they aren't ids."""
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
    """The card ids a text message lists, upper case and each once, in order (Grok Bot's
    `distinctRenderCardEntries`); why they aren't ids."""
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
        # An old question call that asked several questions, or one for typed words.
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
    """A file:// URL, or the path a Mac tool returned, as the file it names."""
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
