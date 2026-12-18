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
    date: str = Field(
        description=(
            "When it was sent, an ISO 8601 time on the user's clock (as its mail service "
            "gave it on cards made before 2026-11-04)."
        )
    )
    subject: str
    preview: str = Field(
        description=(
            "Its opening words, at most a few lines: what it newly says, without the mail "
            "it quotes or link addresses."
        )
    )
    messages: int = Field(
        default=1, description="How many messages its thread had when Atlas wrote the reply."
    )
    mine: bool = Field(
        default=False,
        description=(
            "Whether it is the user's own email, sent from the card's account: a "
            "follow-up on it, as a nudge on a quote nobody answered "
            "(`email_original.answered`)."
        ),
    )


class EmailSenderOption(BaseModel):
    """One verified sender address or connected mailbox the user can send this email from."""

    model_config = ConfigDict(extra="forbid")

    address: str
    connection_id: str
    label: str


class EmailForwarding(BaseModel):
    """The email a forward carries below the user's note, as its card shows it."""

    model_config = ConfigDict(extra="forbid")

    sender: str
    to: str = ""
    cc: str = ""
    date: str = ""
    subject: str = ""
    preview: str = ""
    skipped_attachments: list[str] = Field(
        default_factory=list[str],
        description="Names of original attachments skipped because they exceeded the 2 MB cap.",
    )


def _no_drive(value: DriveState | None) -> bool:
    return value is None


class CardFile(BaseModel):
    """A file an email, Slack or text card sends, as the card shows it."""

    model_config = ConfigDict(extra="forbid")

    name: str
    size: int | None = Field(description="Bytes; null when Atlas doesn't know it until it sends.")
    source: CardFileSource
    drive_state: DriveState | None = Field(
        default=None,
        exclude_if=_no_drive,
        description=(
            "A file Atlas made that is in the user's Drive: `current` when it goes as it "
            "was there when the card was made, `stale` or `removed` when it goes as the "
            "version Atlas made because the Drive couldn't be read or the user removed it "
            "there. Absent for any other file."
        ),
    )


class EmailSignalSpan(BaseModel):
    """One verified signal fact bound to an inline span inside a signal-grounded email draft."""

    model_config = ConfigDict(extra="forbid")

    chip_label: str = Field(min_length=1)
    span_text: str = Field(min_length=1)
    source_connector: str = Field(default="")


class EmailSignalContext(BaseModel):
    """Optional signal-grounded outbound provenance for side-by-side generic vs. grounded diff."""

    model_config = ConfigDict(extra="forbid")

    provenance_chain: list[str] = Field(default_factory=list[str])
    injected_signals: list[EmailSignalSpan] = Field(default_factory=list[EmailSignalSpan])
    generic_template: str | None = Field(
        default=None,
        description="Optional generic baseline draft skipped in favor of the signal-grounded copy.",
    )


class EmailDraft(BaseModel):
    """An email exactly as it will go out: Atlas sends these words and nothing else."""

    model_config = ConfigDict(extra="forbid")

    to: list[str]
    cc: list[str]
    bcc: list[str]
    subject: str
    body: str = Field(
        description=(
            "The words with their few marks (atlas/integrations/email_format.py): bold, "
            "lists, links."
        )
    )
    thread_id: str | None = Field(description="The thread it answers; null for a new email.")
    attached: list[CardFile] = Field(
        default_factory=list[CardFile],
        description="Each attached file, with its size and where it comes from.",
    )
    replying_to: EmailReplyingTo | None = Field(
        default=None,
        description=(
            "The email a reply answers; null for a new email, or when it couldn't be read."
        ),
    )
    forwarding: EmailForwarding | None = Field(
        default=None,
        description="The email being forwarded; null unless this email forwards a message.",
    )
    signature: str = Field(
        default="",
        description=(
            'The words of the user\'s own signature, which goes under the body; "" for none.'
        ),
    )
    footer: str = Field(
        default="",
        description=(
            "For an email of a campaign Atlas runs, the lines it ends with after the "
            "signature (the user's business address, then the reply-stop line), which no "
            'edit changes; "" for any other email.'
        ),
    )
    mailbox: str | None = Field(
        default=None,
        description='The mailbox the card sends from ("Gmail", "Outlook"); null when unknown.',
    )
    from_address: str = Field(
        default="",
        description="The verified sender address the email sends from; empty on legacy cards.",
    )
    from_options: list[EmailSenderOption] = Field(
        default_factory=list[EmailSenderOption],
        description="Verified aliases and (for new emails) connected mailboxes the user can pick.",
    )
    signal_context: EmailSignalContext | None = Field(
        default=None,
        description=(
            "Optional signal provenance and skipped generic baseline when Atlas grounded this "
            "outbound draft in verified Clay, CRM, or call signals."
        ),
    )
    reply_link: str | None = Field(
        default=None,
        description="Web link opening the original email in Gmail or Outlook; null when none.",
    )
    signature_removed: bool = Field(
        default=False,
        description="Whether the user removed their signature from this email draft.",
    )


class _EmailEnvelopeEdits(BaseModel):
    """Recipient and sender fields the user may change on an email card."""

    model_config = ConfigDict(extra="forbid")

    to: list[str] | None = None
    cc: list[str] | None = None
    bcc: list[str] | None = None
    from_address: str | None = None


class EmailEdits(_EmailEnvelopeEdits):
    """The user's changes to an email card; a field left out stays as Atlas wrote it."""

    model_config = ConfigDict(extra="forbid")

    subject: str | None = None
    body: str | None = None
    files: list[int] | None = Field(
        default=None,
        description=(
            "The positions (from 0) of the card's files that stay, in the card's order: ✕ "
            "takes one off. Never a new file, a reorder or a file twice; a file is added "
            "by asking Atlas again."
        ),
    )
    remove_signature: bool | None = Field(
        default=None,
        description=(
            "True to omit the user's signature on this email; false to keep or restore it."
        ),
    )


class ApprovalThreadParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval_id: str


class ThreadMessage(BaseModel):
    """One message of a reply card's thread, as the thread lists it."""

    model_config = ConfigDict(extra="forbid")

    message_id: str
    sender: str
    date: str = Field(description="As its mail service gave it.")
    preview: str = Field(description="Its opening words on one line.")
    mine: bool = Field(description="Sent by the user, from the account the card goes from.")
    draft: bool = Field(description="The user's unsent draft: nobody has received it.")


class ApprovalThreadResult(BaseModel):
    """A reply card's thread, read from the user's mailbox, oldest first."""

    model_config = ConfigDict(extra="forbid")

    messages: list[ThreadMessage]


class ApprovalOriginalParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval_id: str
    message_id: str | None = Field(
        default=None,
        description=(
            "Which message of its thread (`approval.thread`); null for the one the reply answers."
        ),
    )
    pictures: bool = Field(
        default=False,
        description=(
            "Fetch its pictures from the web (they stay blank until the user asks: they "
            "can tell the sender the email was opened)."
        ),
    )
    quoted: bool = Field(
        default=False, description="Keep the earlier mail it quotes, folded away otherwise."
    )


class ApprovalOriginalResult(BaseModel):
    """A message of a reply card's thread, whole, as its sender made it."""

    model_config = ConfigDict(extra="forbid")

    sender: str
    to: str
    cc: str
    date: str
    subject: str
    page: str = Field(
        description=(
            "A whole HTML page of it: its own HTML, or its words when it had none. The "
            "pictures it carries inside itself are in it; its pictures from the web only "
            "when asked for, as data. Nothing in it loads from the web, nothing in it "
            "runs, and its links open in a new window."
        )
    )
    pictures_left_out: int = Field(
        description=(
            "How many pictures it has from the web; 0 when it has none, or they are in `page`."
        )
    )
    has_quoted: bool = Field(
        description="Whether earlier mail it quotes was folded away (`quoted` keeps it)."
    )
    lines: int = Field(
        description="About how many lines of words it shows, for the first height of its frame."
    )


class CardFileParams(BaseModel):
    """One of a card's files, whose words, sheets or picture the side pane reads."""

    model_config = ConfigDict(extra="forbid")

    approval_id: str
    index: int = Field(ge=0, description="Which of the card's files, from 0.")
    name: str | None = Field(
        default=None,
        description=(
            "Its name as the card showed it: a read whose place now holds another file "
            "(one before it was taken off, so the card's files moved up) is refused "
            "rather than reading that one."
        ),
    )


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
