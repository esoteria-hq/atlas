"""What Atlas knows, read from USER.md, MEMORY.md, the voice file, the memory log and the daily
files.

memory.overview serves the overview's points, memory.files every memory file line by line. Each
line comes as stored (`text`, about "the user", as the model reads it), which names it in every
change, and as the page shows it to the user (`shown`, said to them as "you":
`atlas.memory.addressing.as_you`).
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict

# Where a line came from, as far as the engine knows it: a chat or Compose run that wrote it
# (`title` the chat's, when it has one), the user's own words, their Keep of a line Atlas heard
# from someone else, an email the user sent (`title` its subject, `to` whom it went to), or a
# Slack message the user wrote (`channel` its channel, or `to` whom its DM is with), or what the
# user wrote in a window on their computer, read in a Glance (`channel` the app, `title` the
# window's, `computer` which computer).
type MemorySourceKind = Literal["chat", "told", "corrected", "kept", "email", "slack", "glance"]

# The computer a Glance was taken on, as "your …" names it (`files_computer.Word`).
type GlanceComputer = Literal["Mac", "PC", "computer"]

# What a memory in the overview is: a line of About you (USER.md's card), of Context, a
# Preference, how they write, a Fact (MEMORY.md's Facts; `business` from when it was Your
# business), how they sell, a note on one of their briefs, or the switch that briefs only meetings
# with someone from outside their company.
type MemoryPointKind = Literal[
    "about",
    "context",
    "preference",
    "style",
    "business",
    "selling",
    "brief_note",
    "brief_meetings",
]

# About you (the user), What Atlas remembers (their world), or Your briefs.
type MemoryPointGroup = Literal["you", "remembered", "briefs"]

# Why a line left Facts: the user corrected or forgot it, or Atlas updated or removed it, or
# moved it to Archived memory to make room.
type DroppedWhy = Literal["corrected", "forgotten", "updated", "removed", "archived"]

# The file a learned line still lives in.
type LearnedFile = Literal["about", "context", "preferences", "business"]


class MemorySource(BaseModel):
    """Where a line came from: `title`, `to` and `channel` as `MemorySourceKind` says."""

    model_config = ConfigDict(extra="forbid")
    kind: MemorySourceKind
    title: str | None = None
    to: str | None = None
    channel: str | None = None
    computer: GlanceComputer | None = None


class MemoryPoint(BaseModel):
    """One memory in the overview, named in its file by `id` (`about:<hash>`, `selling:<key>`,
    `brief_note:<id>`, `brief_meetings:<pre|post>`).

    `raw` is the words Edit starts from when they aren't `shown` (a How you sell answer's value,
    a brief note's words), as shown. `at`: Unix seconds it was written, when the memory log says.
    """

    model_config = ConfigDict(extra="forbid")
    id: str
    text: str
    shown: str
    group: MemoryPointGroup
    kind: MemoryPointKind
    source: MemorySource | None
    at: float | None
    raw: str | None


class MemoryOverviewParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MemoryOverviewResult(BaseModel):
    """`unavailable`: the sections Atlas couldn't read just now, by name ("About you")."""

    model_config = ConfigDict(extra="forbid")
    points: list[MemoryPoint]
    unavailable: list[str]


class MemoryLine(BaseModel):
    """A line of a memory file; `source` and `at` (Unix seconds) when the memory log has them."""

    model_config = ConfigDict(extra="forbid")
    text: str
    shown: str
    source: MemorySource | None
    at: float | None


class DroppedLine(BaseModel):
    """A line that left Facts, with what a corrected line reads now (`to`; `to_shown` as shown).

    `undo`, for a line moved to Archived memory to make room, is what memory.restore takes to
    bring it back.
    """

    model_config = ConfigDict(extra="forbid")
    text: str
    shown: str
    why: DroppedWhy
    at: float
    to: str | None
    to_shown: str | None
    undo: str | None = None


class BusinessFile(BaseModel):
    """Facts (MEMORY.md's ## Facts; `business` on the wire), with the lines that left it.

    `rewritten_at` is when the hourly memory upkeep last looked for something new to learn, and
    `next_at` when it looks next; both null before its first look.
    """

    model_config = ConfigDict(extra="forbid")
    lines: list[MemoryLine]
    rewritten_at: float | None
    next_at: float | None
    dropped: list[DroppedLine]


class SellingField(BaseModel):
    """One How you sell answer: `key` is one of SELLING_LABELS (generated.ts); `shown` its value
    as the page shows it."""

    model_config = ConfigDict(extra="forbid")
    key: str
    value: str
    shown: str


class AboutFile(BaseModel):
    """About you (USER.md's Name, What to call them, Timezone and Notes), and how full USER.md is
    (characters, its card and Context together)."""

    model_config = ConfigDict(extra="forbid")
    lines: list[MemoryLine]
    used: int
    cap: int


class VoiceLearned(BaseModel):
    model_config = ConfigDict(extra="forbid")
    line: str
    at: float | None


class VoiceFile(BaseModel):
    """Your voice, line by line, with when it was read from the rep's sent mail.

    `read_on`: that date (YYYY-MM-DD, the rep's time zone); `learned_at`: when, in Unix seconds,
    which says whether its lines are new this week; `read_from`: how many emails, when known.
    """

    model_config = ConfigDict(extra="forbid")
    lines: list[str]
    learned: list[VoiceLearned]
    said: list[str]
    read_from: int | None
    read_on: str | None
    learned_at: float | None


class LearnedLine(BaseModel):
    """Something Atlas learned, with where it lives while it is still there (`file`).

    `key`: its learning id in the daily file (a change's id in the memory log for what was
    learned before daily files). `reader`: which of Atlas's own work learned it, when no source
    is named ("a routine"). `said`: the user's own words it was learned from, or the message it
    came from; null when the daily files don't have them.
    """

    model_config = ConfigDict(extra="forbid")
    key: str
    text: str
    shown: str
    file: LearnedFile | None
    source: MemorySource | None
    reader: str | None
    at: float
    said: str | None


# Where a heard line was heard: an email, Slack, another message someone sent (Teams, Google
# Chat, a text, a webhook), or Atlas's own work (a round, a routine's run, a change it noticed).
type HeardIn = Literal["email", "slack", "message", "atlas_work", "mac_files"]

# The file Keep puts a heard line in (`selling`: a How you sell answer).
type HeardFile = Literal["about", "context", "preferences", "business", "selling"]


class ArchivedLine(MemoryLine):
    """A still-current fact outside the prompt, with its original section, when it moved, and
    the restore token for this exact archived version. All sections are included."""

    file: HeardFile
    moved_at: float
    undo: str


class HeardLine(BaseModel):
    """Heard, not yet kept: a line waiting for the user's Keep or Dismiss.

    Work someone else's message started saved it; memory.keep_heard and memory.dismiss_heard
    decide it. The list is newest first.

    `key`: its learning id. `text`: the line Keep writes into `file`. `said`: the message it was
    heard in. `heard_from`: who wrote that message, when Atlas knows. `at`: Unix seconds it was
    heard.
    """

    model_config = ConfigDict(extra="forbid")
    key: str
    text: str
    shown: str
    file: HeardFile
    said: str
    heard_in: HeardIn
    heard_from: str | None
    at: float


class LearnedFileView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lines: list[LearnedLine]
    heard: list[HeardLine]


class MemoryFilesParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MemoryFilesResult(BaseModel):
    """Every memory file's sections; each null when Atlas couldn't read its file. `about` and
    `context` are USER.md's; `business` (Facts), `selling` and `preferences` MEMORY.md's."""

    model_config = ConfigDict(extra="forbid")
    archived: list[ArchivedLine] | None = None
    business: BusinessFile | None
    selling: list[SellingField] | None
    about: AboutFile | None
    context: list[MemoryLine] | None
    preferences: list[MemoryLine] | None
    voice: VoiceFile | None
    learned: LearnedFileView | None
