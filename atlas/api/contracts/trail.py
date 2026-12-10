"""The Trail on the wire (What Atlas did): trail.list pages everything Atlas did, made and learned,
newest first, and trail.read marks rows the user has seen; trail.shown says which Results Home drew;
trail.dismissed lists the cards the user dismissed, which trail.bring_back brings back, and
trail.dismiss_reason keeps the user's reason on one of Atlas's own; trail.undo is a record's
Undo."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.financial import FinancialView
from atlas.api.contracts.request_keys import Keyed
from atlas.api.contracts.worth import Worth
from atlas.store.card_dismissals import DismissReason
from atlas.work_areas import WorkArea

# What a record is: something Atlas made (a brief, a file), did (a card that went, an answer, a
# run) or learned (a memory, a Rolodex fact).
type TrailKind = Literal["made", "did", "learned"]

# Where a record leads: a document (a brief), a published file, a chat, a meeting, What Atlas
# knows (on `tab`), Routines, a person in the Rolodex, an Atlas card (by its id, as
# execution.get reads it), or Settings (on `tab`: "bringing", What Atlas brings you).
type TrailLinkTo = Literal[
    "document", "file", "session", "meeting", "memory", "routines", "person", "card", "settings"
]

# Whose say-so it went on: the user's click (`yes`), spoken approve or typed "send it" while its
# draft card showed (`typed`) on a card, the user's own request (an answer, or work nothing
# checked), one of their routines (by `name`), Atlas alone (its own reading), the hourly round that
# started a Wake-up (`round`, its reason as `name`), the hourly tidy-up that started one to redo a
# card out of date (`tidy_up`, what changed as `name`), or, for work that went with no card, one of
# the user's Auto Review rules (its sentence as `name`), their Always allow on the account's action
# (the account as `name`), Auto Review, or the user's Allow once on an Auto Review card for a call
# of its kind earlier in the same request (`allowed_once`).
type TrailByKind = Literal[
    "yes",
    "spoken",
    "typed",
    "asked",
    "routine",
    "own",
    "round",
    "tidy_up",
    "rule",
    "always_allow",
    "auto_review",
    "allowed_once",
]

# How an inbox read went.
type TrailRunStatus = Literal["success", "failed", "skipped"]

# A record's Undo: `offered` while the user can press it, `undone` once it took. Only a skill the
# skill review saved itself has one (trail.undo).
type TrailUndo = Literal["offered", "undone"]

# A store Atlas couldn't read just now, so its records are missing: the memory log, or LESSONS.md's
# log.
type TrailStore = Literal["learned"]


class TrailLink(BaseModel):
    model_config = ConfigDict(extra="forbid")
    to: TrailLinkTo
    id: str | None = Field(
        description=(
            "The document, file, chat, meeting or person; null for Routines, What Atlas "
            "knows and Settings."
        )
    )
    tab: str | None = Field(
        description=(
            "What Atlas knows's section, such as \"learned\", or Settings' tab, such as "
            '"bringing"; null elsewhere.'
        )
    )


class TrailBy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: TrailByKind
    name: str | None = Field(
        description=(
            "The routine's name, the rule's sentence, the account, the hourly round's "
            "one-line reason for a Wake-up it started (`round`), or what changed for one "
            "the hourly tidy-up started to redo a card (`tidy_up`); null for the rest."
        )
    )


class TrailRun(BaseModel):
    """An inbox read's result: how it went and how many runs that day ended the same way."""

    model_config = ConfigDict(extra="forbid")
    status: TrailRunStatus
    count: int


class TrailSent(BaseModel):
    """What went out, exactly as the user approved it: who to, the subject, the words (an email's
    body, a message's text, a CRM change's fields), or an answer's words."""

    model_config = ConfigDict(extra="forbid")
    to: list[str]
    subject: str | None
    body: str


class TrailOpens(BaseModel):
    """Where a card that went can be seen in its own app: its link (https) and the app's name, for
    the receipt's "Open in Gmail"."""

    model_config = ConfigDict(extra="forbid")
    url: str
    app: str


def _is_unset(value: object) -> bool:
    return value is None or value is False or value == []


type TrailLive = Literal["writing", "paused"]


class TrailRecord(BaseModel):
    """One record. `id` is stable across reads. `at`: Unix seconds it happened. `origin`: what
    made or did it, which picks its mark and sums Atlas's housekeeping in words
    ("document:morning", "file", "email_draft", "calendar", "inbox-sweep", "cron:<routine id>",
    "rolodex" for a page Atlas updated, "memory" for a line it learned, "coding_job" for repository
    work it handed to a coding job, "atlas:<what started it>"
    for a result of its own work: "atlas:check" an Open item's check, "atlas:event" a change an
    app told of, "atlas:round" a Wake-up the hourly round started, "atlas:tidy_up" one the hourly
    tidy-up started to redo a card out of date). `covers`: how many things the
    one record stands for (the rest of a day's Rolodex pages, in one row). `out`: it reached
    someone else in the user's name or changed a business record. `value` is the card's worth
    when it went out, null otherwise (a card with no deal behind it carries none). `answer`: one
    of the month line's answers, a card that went with no Grow or Save figure, counted by
    worth.tally the same way; a chat reply is no record.
    `seen`: the user has seen it on What Atlas did (rows older than a week count as seen).
    `opens`: where a card that went shows in its app; null for anything else.
    `went_without_card`: work that went with no card of its own (a rule, Always allow, Auto
    Review, an Allow once earlier in the request, or the user's request let it go) and reached
    outside or saved a routine or a skill: a card Atlas carried out that went out, or a call Auto
    Review checked as it ran (a run's actions on the cloud computer, a routine or skill saved).
    Home's Today's output lists it until the user has seen it.
    `done_for_you`: a card that went and changed only what the user keeps with Atlas (a Rolodex
    delete or forget, a skill saved): it reached no one, and its record opens its receipt, headed
    Done for you. `changed`: the other pages such a change rewrote (a delete's ties, by name);
    empty for anything else."""

    model_config = ConfigDict(extra="forbid")
    id: str
    kind: TrailKind
    at: float | None
    text: str
    detail: str | None
    origin: str | None
    live: TrailLive | None = Field(description="A brief being written now, or waiting partway.")
    link: TrailLink | None
    out: bool
    by: TrailBy | None
    financial: FinancialView | None = None
    value: Worth | None
    answer: bool
    sent: TrailSent | None
    run: TrailRun | None
    seen: bool
    opens: TrailOpens | None
    went_without_card: bool
    done_for_you: bool = Field(default=False, exclude_if=_is_unset)
    changed: list[str] = Field(default_factory=list[str], exclude_if=_is_unset)
    covers: int = 1
    yes_word: str | None = Field(
        default=None,
        description=(
            'The yes word a decided card\'s yes said ("Accept", "Cancel meeting"), which its '
            "Result says gone through; null where the Trail doesn't know it, and for anything "
            "but a card."
        ),
    )
    undo: TrailUndo | None = Field(
        default=None, description="Its Undo (trail.undo); null for a record with none."
    )
    area: WorkArea | None = Field(
        default=None,
        exclude_if=_is_unset,
        description="The work area of the chat it was done or made in; null for none.",
    )


class TrailListParams(BaseModel):
    """`before`: the `next` of the page read before (an opaque cursor); null reads the newest page,
    with what is being written now first. `kind` and `words` narrow it (words match a record's
    text, detail, what went and its routine's name, ignoring case)."""

    model_config = ConfigDict(extra="forbid")
    before: str | None = Field(default=None, max_length=200)
    kind: TrailKind | None = None
    words: str | None = Field(default=None, max_length=200)
    limit: int = Field(default=50, ge=1, le=200)
    unseen_results: bool = Field(
        default=False,
        description="Home reads unseen work that ran without a card, filtered before pagination.",
    )


class TrailCounts(BaseModel):
    model_config = ConfigDict(extra="forbid")
    made: int
    did: int
    learned: int


class TrailToday(BaseModel):
    """What Atlas did and made today, in the user's day."""

    model_config = ConfigDict(extra="forbid")
    did: int
    made: int


class TrailMonthBy(BaseModel):
    """How many of this month's records that went `out` went on one say-so (`by`, null for
    none): a part of the month line, which counts them all."""

    model_config = ConfigDict(extra="forbid")
    by: TrailBy | None
    count: int


class TrailListResult(BaseModel):
    """`records`: what is being written first, then newest first. `next`: where the next page
    starts, null at the start of the Trail. `counts`: the whole Trail's, whatever the narrowing.
    `month`: the whole Trail's actions in the user's name this month, in the user's month as the
    doors count it, by say-so, whatever the page or narrowing.
    `unreadable`: the stores Atlas couldn't read just now."""

    model_config = ConfigDict(extra="forbid")
    records: list[TrailRecord]
    next: str | None
    counts: TrailCounts
    today: TrailToday
    month: list[TrailMonthBy]
    unreadable: list[TrailStore]


class TrailReadParams(Keyed):
    """The rows the user has now seen, by id."""

    model_config = ConfigDict(extra="forbid")
    ids: list[str] = Field(min_length=1, max_length=500)


class TrailReadResult(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TrailShownParams(Keyed):
    """The Results Home's Today's output drew, by record id: each one behind a card Atlas carried
    out gets its money research, once (a record of any other kind changes nothing)."""

    model_config = ConfigDict(extra="forbid")
    ids: list[str] = Field(min_length=1, max_length=500)


class TrailShownResult(BaseModel):
    model_config = ConfigDict(extra="forbid")


# An Atlas card (execution.get reads it) or an approval card.
type DismissedCardKind = Literal["atlas", "approval"]


class SeenCard(BaseModel):
    """A card that was on screen: an Atlas card by its task id, an approval card by its id."""

    model_config = ConfigDict(extra="forbid")
    card_id: str = Field(min_length=1, max_length=200)
    card: DismissedCardKind


class CardSeenParams(Keyed):
    """The cards that were on screen in a focused window on Needs you or Home.

    Each was at least half on screen for about a second, or opened from its notice. Only the
    first time each was seen is kept."""

    model_config = ConfigDict(extra="forbid")
    cards: list[SeenCard] = Field(min_length=1, max_length=500)


class CardSeenResult(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DismissedCard(BaseModel):
    """A dismissed card, or one Atlas withdrew, as What Atlas did lists it with Bring back.

    An approval card a result's Dismiss took with it isn't listed: it comes back with that
    result."""

    model_config = ConfigDict(extra="forbid")
    card: DismissedCardKind
    id: str
    heading: str = Field(description="The card's heading as it read when dismissed.")
    dismissed_at: float
    withdrawn_reason: str | None = Field(
        default=None,
        exclude_if=_is_unset,
        description=(
            "Why Atlas withdrew this Atlas card itself, in Atlas's words; null when the "
            "user dismissed it."
        ),
    )


class TrailDismissedParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TrailDismissedResult(BaseModel):
    """Newest first."""

    model_config = ConfigDict(extra="forbid")
    cards: list[DismissedCard]


class TrailUndoParams(Keyed):
    """Undo what a record did, by the record's id (`card:<id>`): a skill the skill review saved
    itself is taken away, or an update put back as it was, only while it is still as Atlas saved
    it. Refused for a record with no Undo."""

    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=200)


class TrailUndoResult(BaseModel):
    """`undone`: the record is undone now (a second Undo answers true and changes nothing).
    `said`: what came of it, in plain words for the user ("It changed since Atlas saved it, so
    Undo left it as it is.")."""

    model_config = ConfigDict(extra="forbid")
    undone: bool
    said: str


class TrailBringBackParams(Keyed):
    """Bring a dismissed card back: an Atlas card returns to Home with the approval cards its
    Dismiss took along; an approval card waits for the user's yes again (refused, saying why, when
    its work was stopped or changed since, or what it held was let go: a website's page, a Link
    purchase)."""

    model_config = ConfigDict(extra="forbid")
    card: DismissedCardKind
    id: str


# The user's one tap after Dismiss on a card of Atlas's own work: Not useful, Already handled,
# Wrong time, or Stop bringing these (which is also a Preference in their name).
type CardDismissReason = DismissReason


class TrailDismissReasonParams(Keyed):
    """The user's reason on their Dismiss of cards of Atlas's own work (an Atlas card of work
    Atlas started itself, or approval cards that work proposed: one, or a card group's Dismiss
    all), given in the seconds after it, kept for each of `ids` or for none; a later reason
    replaces an earlier one. Refused, saying why, when any is a card not dismissed, one Atlas took
    off itself, a chat's card, or a card of work the user asked for. `stop_bringing` also keeps
    `Stop bringing me cards like "<heading>".` in Preferences."""

    model_config = ConfigDict(extra="forbid")
    card: DismissedCardKind
    ids: list[str] = Field(min_length=1, max_length=50)
    reason: CardDismissReason


class TrailDismissReasonResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accepted: bool


type TrailBroughtBack = Literal["card", "check"]


class TrailBringBackResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accepted: bool
    brought: TrailBroughtBack = Field(
        default="card",
        description=(
            "What came back: the card itself, or, for a card whose work was stopped and said "
            "nothing (an expired question, a stuck or asking card's Dismiss), its Open item's "
            "check running now, which brings a fresh card only if Atlas still needs the user."
        ),
    )
