"""The user's own methods: the user as Account shows them (`rep.get`, `rep.rename`,
`rep.forget_device`), their business address (`rep.business_address`,
`rep.save_business_address`), and Privacy's two doors: every session the user had with Atlas and
its memory of them, exported (`rep.export`) or forgotten (`rep.forget`)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.device import DevicePlatform
from atlas.api.contracts.request_keys import Keyed

# The connections whose mailbox is the user's.
type MailProvider = Literal["google", "microsoft"]


class RepGetParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RepMailbox(BaseModel):
    """The user's first Google or Microsoft connection: the mailbox Atlas reads."""

    model_config = ConfigDict(extra="forbid")
    provider: MailProvider
    address: str


class RepDevice(BaseModel):
    """A computer signed in to the user's Atlas, as it last said on the device line.
    `signed_in_as`: the gateway Device (`AccountDevice.id`) whose key its line last came through;
    null for one on the shared key."""

    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    platform: DevicePlatform
    # Unix seconds.
    last_seen: float
    signed_in_as: str | None


class RepTimezone(BaseModel):
    """The user's time zone: the zone of the computer whose own clock moved there last."""

    model_config = ConfigDict(extra="forbid")
    # The zone's current IANA name, such as "Asia/Kolkata".
    name: str
    # The computer it came from, one of `devices`; null when none still listed says it.
    device_id: str | None


class RepView(BaseModel):
    """`name`: the one the user saved, else their first Google or Microsoft connection's; null when
    neither gives one. `addresses`: every address that is the user (each connection's and the
    aliases found for them), lowercase and sorted. `devices`: the one seen last first. `timezone`:
    null until a computer says its zone."""

    model_config = ConfigDict(extra="forbid")
    name: str | None
    mailbox: RepMailbox | None
    addresses: list[str]
    devices: list[RepDevice]
    timezone: RepTimezone | None


class RepRenameParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    # Spaces are collapsed and trimmed; empty after that, or over 60 characters, is refused.
    name: str = Field(min_length=1)


class RepRenameResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str


class RepBusinessAddressParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BusinessAddress(BaseModel):
    """The user's company and its postal address on one line, which end every email of a campaign
    Atlas runs (its footer, with the reply-stop line)."""

    model_config = ConfigDict(extra="forbid")
    company: str
    address: str


class RepBusinessAddress(BaseModel):
    """null until the user saves one, in Account or when Atlas asks in chat."""

    model_config = ConfigDict(extra="forbid")
    business_address: BusinessAddress | None


class RepSaveBusinessAddressParams(Keyed):
    """Spaces are collapsed and the address's lines joined with commas; either empty after that,
    a company over 120 characters or an address over 300, is refused."""

    model_config = ConfigDict(extra="forbid")
    company: str
    address: str


class RepForgetDeviceParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    device_id: str


class RepForgetDeviceResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # False when the computer wasn't listed.
    forgotten: bool


class RepClockParams(Keyed):
    """The zone the website's browser clock is in, as an IANA name ("Europe/London")."""

    model_config = ConfigDict(extra="forbid")
    timezone: str = Field(min_length=1, max_length=64)


class RepClockResult(BaseModel):
    """`moved`: the user's time zone moved to it, this browser's own zone having changed."""

    model_config = ConfigDict(extra="forbid")
    moved: bool


class RepExportParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


# Who said a message in an exported session.
type ExportedSpeaker = Literal["you", "atlas"]
# Where a session was had: a chat, or Compose.
type ExportedSessionKind = Literal["chat", "compose"]


class ExportedMessage(BaseModel):
    """A message as the user saw it: theirs or Atlas's words, never a tool's output."""

    model_config = ConfigDict(extra="forbid")
    said_by: ExportedSpeaker
    text: str
    # When, in seconds since the epoch.
    at: float


class ExportedSession(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    kind: ExportedSessionKind
    # Empty until it has a title.
    title: str
    last_activity_at: float
    messages: list[ExportedMessage]


class ExportedMemory(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Who the user is (USER.md's entries).
    about_you: list[str]
    # Atlas's notes on the user's world (MEMORY.md's entries).
    notes: list[str]
    # How the user writes, learned from mail they sent; null until it is.
    your_voice: str | None


class ExportedRolodexFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Its path in the Rolodex's folder (people/priya-shah.md, raw/2026/10/gm-7.md, index.md).
    path: str
    text: str


class ExportedGlance(BaseModel):
    """A Glance as the Mac sent it: the text of the window in front, where and when."""

    model_config = ConfigDict(extra="forbid")
    id: str
    # When it was taken, in seconds since the epoch.
    taken_at: float
    app: str
    bundle_id: str
    title: str
    url: str | None
    text: str


class ExportedGlanceDay(BaseModel):
    """The Glances of one of the user's days (YYYY-MM-DD), in the order they were taken."""

    model_config = ConfigDict(extra="forbid")
    day: str
    glances: list[ExportedGlance]


class RepExportResult(BaseModel):
    """Every session the user had with Atlas (their chats and Compose, the newest first; a
    meeting's page asks are the meeting's), its memory of them, the Rolodex's files and the
    Glances kept, by day (the newest first), as one file."""

    model_config = ConfigDict(extra="forbid")
    # In seconds since the epoch.
    exported_at: float
    sessions: list[ExportedSession]
    memory: ExportedMemory
    rolodex: list[ExportedRolodexFile]
    glances: list[ExportedGlanceDay]


class RepForgetParams(Keyed):
    model_config = ConfigDict(extra="forbid")


class RepForgetResult(BaseModel):
    """What Forget everything did: the sessions and memory it deleted, and who it kept Left out."""

    model_config = ConfigDict(extra="forbid")
    # How many sessions were deleted.
    sessions: int
    # Whether Atlas held any memory of the user to forget.
    memory: bool
    # How many people who asked not to be written to, or whom the user left out, Atlas still
    # keeps, by their address alone and Left out, so it never writes to them.
    kept_left_out: int
