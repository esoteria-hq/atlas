"""Calendar, retained recordings, transcript downloads and a meeting's Page ask."""

from datetime import datetime, timedelta
from typing import Literal, Self
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from atlas.api.contracts.account import AccountProvider
from atlas.api.contracts.approvals import ApprovalCard, DecisionBy
from atlas.api.contracts.compose import OnScreen
from atlas.api.contracts.request_keys import Keyed


class Wire(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


type MeetingBriefState = Literal["absent", "drafting", "ready", "failed"]
type TranscriptState = Literal["absent", "pending", "transcribing", "ready", "failed"]
# Why a recording has no write-up of its own: nobody spoke on it (its write-up, when there is one,
# is only the note saying so).
type WhyUnwritten = Literal["no_speech"]
# Why a meeting has no write-up: its recording's why, or Atlas couldn't transcribe the recording.
type WhyMeetingUnwritten = WhyUnwritten | Literal["failed"]


class CalendarAccount(Wire):
    id: str
    provider: AccountProvider
    address: str


class CalendarSelectParams(Keyed, Wire):
    connection_id: str


class CalendarSelectResult(Wire):
    connection_id: str


class Meeting(Wire):
    id: str
    connection_id: str | None = None
    title: str
    start: datetime
    end: datetime
    attendees: list[str]
    organizer: str = Field(
        default="",
        description='The organiser\'s address as the calendar names it; "" when it names none.',
    )
    join_url: str | None = None
    all_day: bool = False
    location: str = ""
    agenda: str = ""
    declined: bool = False
    accepted: bool = False
    off_calendar: bool = False
    briefs_enabled: bool = False
    brief_id: str | None = None
    write_up_id: str | None = None
    brief_state: MeetingBriefState = "absent"
    write_up_state: MeetingBriefState = "absent"
    transcript_state: TranscriptState = "absent"
    unwritten: WhyMeetingUnwritten | None = None


class CalendarListParams(Wire):
    start: AwareDatetime
    end: AwareDatetime
    connection_id: str | None = None

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.end <= self.start or (self.end - self.start).days > 93:
            raise ValueError("Choose an end after the start, within three months.")
        return self


type CalendarState = Literal["connected", "off"]


class CalendarListResult(Wire):
    calendar: CalendarState
    connection_id: str | None = None
    accounts: list[CalendarAccount]
    meetings: list[Meeting]
    incomplete: bool = False
    calendar_problem: str | None = None


class CalendarCreateParams(CalendarListParams):
    request_id: UUID = Field(default_factory=uuid4)
    title: str = Field(min_length=1, max_length=300)
    attendees: list[str] = Field(default_factory=list, max_length=100)
    location: str = Field(default="", max_length=2000)
    agenda: str = Field(default="", max_length=10000)
    conference: bool = True
    by: DecisionBy = Field(
        default="pressed",
        description=(
            "Who decided it: the user's click, or Find a time's \"Send the invite\" said "
            "through Compose; either sends it. Not part of the invitation's identity."
        ),
    )

    @field_validator("title")
    @classmethod
    def titled(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Give the meeting a title.")
        return value.strip()

    @field_validator("attendees")
    @classmethod
    def addresses(cls, values: list[str]) -> list[str]:
        if any("@" not in v or any(c.isspace() for c in v.strip()) for v in values):
            raise ValueError("Use an email address for each attendee.")
        return list(dict.fromkeys(v.strip().lower() for v in values))


class CalendarCreateResult(Wire):
    meeting: Meeting | None = Field(
        default=None,
        description="The meeting made; None when the invite waits on its card instead.",
    )
    card: ApprovalCard | None = Field(
        default=None,
        description=(
            "A spoken invite the floor holds (more than ten guests): pending, nothing sent yet."
        ),
    )


class BusySpan(Wire):
    start: datetime
    end: datetime


class CalendarFreeBusyParams(Wire):
    """Find a time's busy read, of at most 20 guests over at most 62 days.

    That is what Microsoft's getSchedule answers in one ask, and well inside Google's freeBusy
    limit of 50 calendars."""

    start: AwareDatetime
    end: AwareDatetime
    attendees: list[str] = Field(default_factory=list, max_length=20)
    connection_id: str | None = None

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.end <= self.start or self.end - self.start > timedelta(days=62):
            raise ValueError("Choose an end after the start, within 62 days.")
        return self

    @field_validator("attendees")
    @classmethod
    def addresses(cls, values: list[str]) -> list[str]:
        return CalendarCreateParams.addresses(values)


class CalendarFreeBusyResult(Wire):
    """Busy times for Find a time, null wherever Atlas couldn't see them.

    `mine` is null when none of the user's own calendars could say (no free time is vouched for); a
    guest is null when Atlas can't see their calendar. `incomplete` when any calendar of the user's
    couldn't answer, each named in `problems`."""

    connection_id: str | None = None
    mine: list[BusySpan] | None
    guests: dict[str, list[BusySpan] | None]
    problems: list[str] = Field(default_factory=list)
    incomplete: bool = False


class MeetingParams(Wire):
    meeting_id: str = Field(min_length=1, max_length=100)


class TranscriptTurn(Wire):
    at_sec: float = Field(ge=0)
    speaker: str
    text: str


class SpeakerTurn(Wire):
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    speaker: int = Field(ge=0, le=31)

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.end <= self.start:
            raise ValueError("A speaker turn ends after it starts.")
        return self


class TimeSpan(Wire):
    """Seconds from the recording's start."""

    start: float = Field(ge=0)
    end: float = Field(gt=0)

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.end <= self.start:
            raise ValueError("A span ends after it starts.")
        return self


type RecordingEndedBy = Literal["schedule", "quit", "external"]


class RecordingRegisterParams(Wire):
    recording_id: UUID
    meeting_id: str | None = Field(default=None, max_length=100)
    title: str = Field(min_length=1, max_length=300)
    started_at: AwareDatetime
    ended_at: AwareDatetime
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    speakers: list[SpeakerTurn] = Field(
        default_factory=lambda: list[SpeakerTurn](), max_length=200000
    )
    ended_by: RecordingEndedBy | None = None
    capture_loss_ms: int = Field(default=0, ge=0)
    stalled_ms: int = Field(default=0, ge=0)
    mic_silent: bool = False
    asides: list[TimeSpan] = Field(
        default_factory=lambda: list[TimeSpan](),
        max_length=5000,
        description=(
            "When the user was talking to Atlas itself (Dictate or Talk to Atlas "
            "listening) during the recording: their mic words then are left out of the "
            "meeting's transcript."
        ),
    )

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.ended_at <= self.started_at:
            raise ValueError("The recording ends after it starts.")
        return self


type WhosePromise = Literal["user", "theirs", "unclear"]
type PromiseDoer = Literal["atlas", "you"]
type PromiseFiled = Literal["pending", "waiting", "done", "failed"]


class MeetingPromise(Wire):
    """Something promised in the meeting, with the transcript's words it was said in."""

    index: int = Field(
        description="Its place among the write-up's promises, which an answer about it names."
    )
    whose: WhosePromise = Field(description="The user's own, someone else's, or no one's for sure.")
    who: str = Field(
        description=(
            "The other side of it as the write-up names them: whom the user promised, or who "
            "promised."
        )
    )
    task: str
    quote: str
    condition: str | None = Field(
        description='A condition or hedge as said ("if legal signs off"); null for a firm promise.'
    )
    due: str | None = Field(
        description='A YYYY-MM-DD day, or the words it was said in ("next week").'
    )
    doer: PromiseDoer | None = Field(
        description="For the user's own: Atlas can do it when asked, or only the user can."
    )
    needs: str | None = Field(description="What Atlas needs from the user before it can.")
    filed: PromiseFiled | None = Field(
        default=None,
        description=(
            "Asked of Atlas (Tell Atlas), and where it stands (`promise_states`): Atlas on it, "
            "waiting on the user (a card or question in its chat, or the chat ended with nothing "
            "done), done once something of it went out or was made, or failed or stopped with "
            "nothing done."
        ),
    )


type RiskBasis = Literal["said", "inferred"]


class MeetingRisk(Wire):
    """What could still go wrong or stays open, raised in the meeting or Atlas's own reading."""

    text: str
    basis: RiskBasis = Field(
        description=(
            '"said": someone in the meeting raised it, in the transcript\'s words (quote); '
            '"inferred": Atlas\'s own reading of the transcript (no quote).'
        )
    )
    quote: str | None


type UnbackedSection = Literal["decisions", "actions"]


class UnbackedLine(Wire):
    """A line of the write-up the transcript doesn't back, taken out of its parts."""

    section: UnbackedSection
    line: str


type WriteUpVerdict = Literal["up", "down"]
type VisualMediaType = Literal["image/png", "image/jpeg", "image/webp"]


class MeetingVisual(Wire):
    """A shared-screen visual kept with the meeting's write-up."""

    tag: str
    at_sec: float
    caption: str
    media_type: VisualMediaType
    width: int = 0
    height: int = 0


class WriteUpParts(Wire):
    """The meeting's newest write-up in parts, each decision and promise backed by the
    transcript."""

    write_up_id: str
    summary: str
    decisions: list[str]
    risks: list[MeetingRisk]
    promises: list[MeetingPromise]
    unbacked: list[UnbackedLine]
    verdict: WriteUpVerdict | None = Field(
        default=None, description="The user's thumbs up or down on this write-up."
    )
    rewritten: bool = Field(
        default=False, description="It is a rewrite, and the write-up it replaced can be put back."
    )
    moments: list[str] | None = Field(
        default=None,
        description=(
            "Questions that find a moment in the transcript, each backed by its words; none when "
            "the meeting holds nothing worth finding, null for a write-up read before Atlas "
            "wrote them."
        ),
    )
    visuals: list[MeetingVisual] = Field(
        default_factory=lambda: list[MeetingVisual](),
        description="Shared-screen visuals kept with the write-up, in timestamp order.",
    )


type RecordingState = Literal["pending", "transcribing", "ready", "failed"]


class Recording(Wire):
    id: str
    meeting_id: str
    title: str
    started_at: datetime
    ended_at: datetime
    state: RecordingState
    problem: str | None = None
    turns: list[TranscriptTurn]
    ended_by: RecordingEndedBy | None = None
    capture_loss_ms: int = 0
    stalled_ms: int = 0
    mic_silent: bool = False
    speaker_bleed: bool = Field(
        default=False,
        description=(
            "Its transcript found the far end coming back through the user's speakers "
            "into their mic: the page suggests headphones next time."
        ),
    )
    skipped: WhyUnwritten | None = Field(
        default=None, description="Transcribed, and not one turn with words."
    )
    write_up: WriteUpParts | None = Field(
        default=None,
        description=(
            "The meeting's write-up in parts; null until it is written and read, or when "
            "it couldn't be read into parts (its words are the write-up document)."
        ),
    )


class MeetingGetResult(Wire):
    meeting: Meeting | None = None
    recording: Recording | None = None


class RecordingRegisterResult(Wire):
    recording: Recording


class RecordingParams(Wire):
    recording_id: UUID


class RecordingChangeParams(Keyed, RecordingParams):
    """RecordingParams for a method that changes something: with its request key."""


class RecordingRenameParams(Keyed, RecordingParams):
    title: str = Field(min_length=1, max_length=120)

    @field_validator("title")
    @classmethod
    def titled(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Give the meeting a name.")
        return " ".join(value.split())


class SpeakerRenameParams(Keyed, RecordingParams):
    from_name: str = Field(min_length=1, max_length=80)
    to_name: str = Field(min_length=1, max_length=80)


class TranscriptDownloadResult(Wire):
    name: str
    text: str


class MeetingAskParams(Keyed, MeetingParams):
    text: str = Field(min_length=1, max_length=32000)
    on_screen: OnScreen | None = Field(
        default=None, description="Said over Atlas's window, not typed: what the window showed."
    )


type AnswerStatus = Literal["complete", "streaming"]


class MeetingAnswerResult(Wire):
    text: str
    status: AnswerStatus = "complete"
    session_id: str | None = None
    task_id: str | None = None


class AnsweredAsk(Wire):
    question: str
    answer: str


class MeetingHistoryResult(Wire):
    asks: list[AnsweredAsk]
    session_id: str | None = None


class RecordingUploadResult(Wire):
    recording_id: str
    stored: bool


class RecordingVisualParams(Wire):
    recording_id: UUID
    tag: str = Field(pattern=r"^S[1-9]\d{0,4}$")


class RecordingVisualResult(Wire):
    tag: str
    at_sec: float
    caption: str
    media_type: VisualMediaType
    data: str
    width: int = 0
    height: int = 0


class RecordingVisualUploadResult(Wire):
    recording_id: str
    tag: str
    stored: bool


type MeetingCaptureStage = Literal["idle", "starting", "recording", "saving"]


class MeetingCaptureState(Wire):
    state: MeetingCaptureStage = "idle"
    meeting_id: str | None = None
    title: str = ""
    started_at: str | None = None
    problem: str | None = None
    needs_mic: bool = Field(
        default=False,
        description=(
            "The last start was refused for the microphone: the Record key offers its settings."
        ),
    )
    pending_uploads: int = 0
