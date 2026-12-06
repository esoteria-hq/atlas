"""What an email card carries and reads beyond the card itself: the email as it would go, its
card files (`CardFile`, as a Slack or text card's are shown too), the email a reply answers and
that email's thread, read whole for the user (`approval.thread`, `approval.original`), and a card's
files, read to see them before they go (`approval.card_file`, and their words, sheets or a
picture the desktop can't draw: `approval.card_file_text`, `_sheets`, `_picture`)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.artifacts import DriveState

# Where a card's file comes from (`atlas.connections.file_sources`): the user's Drive or OneDrive,
# an email, the cloud computer, a file the user sent in the chat, a file Atlas made, or a file
# posted in Slack. Each opens from the card (`approval.card_file`).
type CardFileSource = Literal[
    "file", "email", "cloud_computer", "message_file", "published", "slack"
]


class EmailReplyingTo(BaseModel):
    """The email a reply answers, as its card shows it before the user opens it whole."""

    model_config = ConfigDict(extra="forbid")

    sender: str
    # When it was sent, an ISO 8601 time on the user's clock (as its mail service gave it on cards
    # made before 2026-11-04).
    date: str
    subject: str
    # Its opening words, at most a few lines: what it newly says, without the mail it quotes or
    # link addresses.
    preview: str
    # How many messages its thread had when Atlas wrote the reply.
    messages: int = 1
    # Whether it is the user's own email, sent from the card's account: a follow-up on it, as a
    # nudge on a quote nobody answered (`email_original.answered`).
    mine: bool = False


def _no_drive(value: DriveState | None) -> bool:
    return value is None


class CardFile(BaseModel):
    """A file an email, Slack or text card sends, as the card shows it."""

    model_config = ConfigDict(extra="forbid")

    name: str
    # Bytes; null when Atlas doesn't know it until it sends.
    size: int | None
    source: CardFileSource
    # A file Atlas made that is in the user's Drive: `current` when it goes as it was there when
    # the card was made, `stale` or `removed` when it goes as the version Atlas made because the
    # Drive couldn't be read or the user removed it there. Absent for any other file.
    drive_state: DriveState | None = Field(default=None, exclude_if=_no_drive)


class EmailDraft(BaseModel):
    """An email exactly as it will go out: Atlas sends these words and nothing else."""

    model_config = ConfigDict(extra="forbid")

    to: list[str]
    cc: list[str]
    bcc: list[str]
    subject: str
    # The words with their few marks (atlas/integrations/email_format.py): bold, lists, links.
    body: str
    # The thread it answers; null for a new email.
    thread_id: str | None
    # Each attached file, with its size and where it comes from.
    attached: list[CardFile] = Field(default_factory=list[CardFile])
    # The email a reply answers; null for a new email, or when it couldn't be read.
    replying_to: EmailReplyingTo | None = None
    # The words of the user's own signature, which goes under the body; "" for none.
    signature: str = ""
    # For an email of a campaign Atlas runs, the lines it ends with after the signature (the user's
    # business address, then the reply-stop line), which no edit changes; "" for any other email.
    footer: str = ""


class EmailEdits(BaseModel):
    """The user's changes to an email card; a field left out stays as Atlas wrote it."""

    model_config = ConfigDict(extra="forbid")

    to: list[str] | None = None
    cc: list[str] | None = None
    bcc: list[str] | None = None
    subject: str | None = None
    body: str | None = None
    # The positions (from 0) of the card's files that stay, in the card's order: ✕ takes one off.
    # Never a new file, a reorder or a file twice; a file is added by asking Atlas again.
    files: list[int] | None = None


class ApprovalThreadParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval_id: str


class ThreadMessage(BaseModel):
    """One message of a reply card's thread, as the thread lists it."""

    model_config = ConfigDict(extra="forbid")

    message_id: str
    sender: str
    # As its mail service gave it.
    date: str
    # Its opening words on one line.
    preview: str
    # Sent by the user, from the account the card goes from.
    mine: bool
    # The user's unsent draft: nobody has received it.
    draft: bool


class ApprovalThreadResult(BaseModel):
    """A reply card's thread, read from the user's mailbox, oldest first."""

    model_config = ConfigDict(extra="forbid")

    messages: list[ThreadMessage]


class ApprovalOriginalParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval_id: str
    # Which message of its thread (`approval.thread`); null for the one the reply answers.
    message_id: str | None = None
    # Fetch its pictures from the web (they stay blank until the user asks: they can tell the
    # sender the email was opened).
    pictures: bool = False
    # Keep the earlier mail it quotes, folded away otherwise.
    quoted: bool = False


class ApprovalOriginalResult(BaseModel):
    """A message of a reply card's thread, whole, as its sender made it."""

    model_config = ConfigDict(extra="forbid")

    sender: str
    to: str
    cc: str
    date: str
    subject: str
    # A whole HTML page of it: its own HTML, or its words when it had none. The pictures it
    # carries inside itself are in it; its pictures from the web only when asked for, as data.
    # Nothing in it loads from the web, nothing in it runs, and its links open in a new window.
    page: str
    # How many pictures it has from the web; 0 when it has none, or they are in `page`.
    pictures_left_out: int
    # Whether earlier mail it quotes was folded away (`quoted` keeps it).
    has_quoted: bool
    # About how many lines of words it shows, for the first height of its frame.
    lines: int


class CardFileParams(BaseModel):
    """One of a card's files, whose words, sheets or picture the side pane reads."""

    model_config = ConfigDict(extra="forbid")

    approval_id: str
    # Which of the card's files, from 0.
    index: int = Field(ge=0)
    # Its name as the card showed it: a read whose place now holds another file (one before it
    # was taken off, so the card's files moved up) is refused rather than reading that one.
    name: str | None = None


class CardFileReadParams(CardFileParams):
    """One of a card's files, read a chunk (at most 1 MiB) at `offset`."""

    offset: int = Field(default=0, ge=0)


class CardFileReadResult(BaseModel):
    """A chunk (at most 1 MiB, base64) of a file an email, Slack or text card sends, to see it
    before it goes."""

    model_config = ConfigDict(extra="forbid")

    data: str
    next_offset: int
    eof: bool
    size: int
    media_type: str
