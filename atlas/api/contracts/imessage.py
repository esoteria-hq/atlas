"""iMessage on the user's Mac over the device line: searching, reading, staging and sending texts
(`desktop/src/main/imessage/`)."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class ImessageSearchParams(BaseModel):
    """Texts holding every word of `query` and/or sent by or to `person`, newest first, between
    `after` and `before` (ISO 8601; null: from the first text there is, up to now); with
    `cursor` (a page's `next_cursor`), from where that page stopped."""

    model_config = ConfigDict(extra="forbid")

    query: str | None
    # A phone number or email as Messages knows them.
    person: str | None
    after: str | None
    before: str | None
    limit: int
    # Each text whole (`TextMessage`'s guid, mentions, edits, unsends; reactions, replies and
    # group events where a conversation is read). An engine that leaves it out gets the shape
    # it knows.
    full: bool = Field(default=False, exclude_if=lambda value: not value)
    cursor: str | None = Field(default=None, exclude_if=lambda value: value is None)


def _missing_id(value: str | None) -> bool:
    return value is None


def _unset(value: object) -> bool:
    return value is None or value == []


# A tapback, as Messages names the kinds; `emoji` says which for an emoji one.
type ReactionKind = Literal[
    "love", "like", "dislike", "laugh", "emphasis", "question", "emoji", "sticker"
]


class Reaction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: ReactionKind
    emoji: str | None = Field(default=None, exclude_if=_unset)
    # Who reacted: a phone number or email, or "me".
    sender: str


class ImessageAttachment(BaseModel):
    """A file a text carries, as Messages keeps it."""

    model_config = ConfigDict(extra="forbid")

    # Messages' own id for the file, which imessage.attachment takes with the text's guid.
    id: str
    name: str
    mime: str | None = Field(default=None, exclude_if=_unset)
    bytes: int | None = Field(default=None, exclude_if=_unset)
    # Messages has the file on this Mac; one still in iCloud or never downloaded can't be read.
    downloaded: bool


class TextMessage(BaseModel):
    """One text, iMessage or SMS, as Messages holds it."""

    model_config = ConfigDict(extra="forbid")

    message_id: str | None = Field(default=None, exclude_if=_missing_id)
    # The conversation it is in, for imessage_read.
    chat_id: str
    # The conversation as it reads: a group's name or people, else the other person's handle.
    chat: str
    group: bool
    # Who sent it: a phone number or email, or "me".
    sender: str
    from_me: bool
    # When it was sent, ISO 8601 in UTC.
    sent: str
    # iMessage, SMS or RCS.
    service: str
    # The words; for an event, what happened ("renamed the conversation “Acme deal”"); "[unsent]"
    # for a text its sender took back.
    text: str
    # The rest only when asked `full`. Messages' own id for it, which replies and files name.
    guid: str | None = Field(default=None, exclude_if=_unset)
    # Not a text: someone joined, left or renamed a group, which `text` says.
    event: bool = Field(default=False, exclude_if=lambda value: not value)
    reactions: list[Reaction] = Field(default_factory=list[Reaction], exclude_if=_unset)
    # The guid of the text it replies to, in a thread.
    reply_to: str | None = Field(default=None, exclude_if=_unset)
    # Handles it @-mentions.
    mentions: list[str] = Field(default_factory=list[str], exclude_if=_unset)
    # When it was last edited, or taken back, ISO 8601 in UTC.
    edited_at: str | None = Field(default=None, exclude_if=_unset)
    unsent_at: str | None = Field(default=None, exclude_if=_unset)
    # The files it carries.
    attachments: list[ImessageAttachment] = Field(
        default_factory=list[ImessageAttachment], exclude_if=_unset
    )


class ImessageSearchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: list[TextMessage]
    # More texts matched than the limit.
    more: bool
    # The name in the Mac's Contacts of each handle shown, when Contacts is on there and the
    # engine asked `full`.
    names: dict[str, str] = Field(default_factory=dict[str, str], exclude_if=_unset)
    # The earliest time searched, ISO 8601 in UTC: `after`, the first text there is, or how far
    # back a search that stopped early reached.
    searched_from: str
    # Where to go on from, given back as `cursor`; null when nothing older is left. Only to an
    # engine that asks `full`.
    next_cursor: str | None = Field(default=None, exclude_if=lambda value: value is None)


def _no_ids(value: bool) -> bool:
    return not value


class ImessageReadParams(BaseModel):
    """One conversation, by its id from a search, or the user's one-to-one with `person`: its
    newest texts before `before` (ISO 8601; null: now), newest first; with `cursor` (a page's
    `next_cursor`), those older than the oldest text that page showed, to the nanosecond and then
    in Messages' own order, so none sent the same second is skipped."""

    model_config = ConfigDict(extra="forbid")

    chat_id: str | None
    person: str | None
    before: str | None
    limit: int
    cursor: str | None = None
    include_ids: bool = Field(default=False, exclude_if=_no_ids)
    # As ImessageSearchParams' `full`.
    full: bool = Field(default=False, exclude_if=_no_ids)


# The service a conversation goes over, as Messages names it; the Mac says iMessage for any other.
type ImessageService = Literal["iMessage", "SMS", "RCS"]


def _unsaid(value: ImessageService | None) -> bool:
    return value is None


class Conversation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chat_id: str
    name: str
    group: bool
    # Everyone in it besides the user, by phone number or email.
    people: list[str]
    # The service it goes over. A Mac running an older Atlas leaves it out.
    service: ImessageService | None = Field(default=None, exclude_if=_unsaid)


class ImessageReadResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation: Conversation
    messages: list[TextMessage]
    # Older texts are there.
    more: bool
    # As ImessageSearchResult's `names`.
    names: dict[str, str] = Field(default_factory=dict[str, str], exclude_if=_unset)
    # Reads on from the oldest text shown, given back as `cursor`; null when there are no older.
    # A Mac running an older Atlas leaves it out (its desktop updates on its own).
    next_cursor: str | None = None


def _no_files(files: list[str]) -> bool:
    return not files


class ImessageSendParams(BaseModel):
    """A text sent from Messages as the user: into the conversation `chat_id` (a group, or a
    one-to-one over the service it uses: iMessage, SMS or RCS), else to `to`'s handle over
    iMessage. The words go first (none when `text` is empty), then each of `files` as its own
    bubble, each a path `imessage.stage` gave; a path anywhere else is refused before anything
    goes. Each file is confirmed by its outgoing row in Messages' database."""

    model_config = ConfigDict(extra="forbid")

    chat_id: str | None
    to: str | None
    text: str
    files: list[str] = Field(default_factory=list[str], exclude_if=_no_files)


class ImessageSendResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The conversation or handle Messages was given it for; Messages may still fail to deliver.
    sent_to: str
    # Messages wrote each file's outgoing row within about 10 seconds; false when one didn't
    # show (or one failed after the words went), so it may not have gone. True with no files.
    confirmed: bool = True


class ImessageStageParams(BaseModel):
    """Up to 1 MiB (1,048,576 bytes) of a file a text will carry, from `offset`, all of one file
    in order, written only into Atlas's own folder in Messages' attachments
    (`~/Library/Messages/Attachments/Atlas/<card>/<name>`), where Messages may read it: it
    fails a file anywhere else as Not Delivered. `name` is made safe there (no folders, no
    leading dot). The bytes wait under a hidden name until the chunk that `end`s them; a file
    already there under that name is replaced. Refused as `bad_request` for a chunk out of
    order."""

    model_config = ConfigDict(extra="forbid")

    # The card the text is: hex, never a path.
    card: Annotated[str, Field(pattern=r"^[0-9a-f]{8,64}$")]
    name: Annotated[str, Field(min_length=1)]
    offset: Annotated[int, Field(ge=0)]
    # The bytes, base64.
    data: str
    end: bool


class ImessageStageResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Where the file is staged (or, before its last chunk, will be): the path imessage.send takes.
    path: str


class ImessageAttachmentParams(BaseModel):
    """Up to 1 MiB (1,048,576 bytes) from `offset` of the file `attachment` that the text
    `message` carries (both Messages' guids). Only a file in Messages' own folder is read, at most
    100 MiB; a HEIC or HEIF picture comes as a JPEG. Refused `not_found` for a file Messages
    doesn't have for that text, `not_downloaded` for one not on this Mac, `bad_request` for one
    too big."""

    model_config = ConfigDict(extra="forbid")

    message: Annotated[str, Field(min_length=1)]
    attachment: Annotated[str, Field(min_length=1)]
    offset: Annotated[int, Field(ge=0)]


class ImessageAttachmentResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    mime: str | None
    # The bytes, base64.
    data: str
    # The whole file's size in bytes.
    size: int
    # These bytes reach the end of the file.
    end: bool


class ImessageChatsParams(BaseModel):
    """The user's conversations in Messages, newest first: those whose name holds `name` (any
    case), those with `person` in them, or all."""

    model_config = ConfigDict(extra="forbid")

    name: str | None
    # A phone number or email as Messages knows them.
    person: str | None
    limit: Annotated[int, Field(ge=1, le=500)]


class ImessageChat(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chat_id: str
    name: str
    group: bool
    people: list[str]
    service: ImessageService
    # When its newest text came, ISO 8601 in UTC; null for one with none.
    last: str | None


class ImessageChatsResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chats: list[ImessageChat]
    more: bool
    # As ImessageSearchResult's `names`.
    names: dict[str, str] = Field(default_factory=dict[str, str], exclude_if=_unset)


class ImessageActivityParams(BaseModel):
    """How many texts each conversation had between `after` and `before` (ISO 8601; null: up to
    now), tapbacks and group events left out, the busiest-lately first."""

    model_config = ConfigDict(extra="forbid")

    after: str
    before: str | None
    limit: Annotated[int, Field(ge=1, le=500)]


class ImessageActivityChat(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chat_id: str
    name: str
    group: bool
    people: list[str]
    # Texts in the window, and how many of them the user sent.
    count: int
    sent_by_me: int
    # The newest text in the window, ISO 8601 in UTC.
    last: str


class ImessageActivityResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chats: list[ImessageActivityChat]
    more: bool
