"""Settings › What Atlas brings you: the user's one place for what Atlas brings them unasked
(.scratch/proactivity-lessons/spec.md, The page). Their level, when Atlas may write to them first
and how often, their standing checks, their Preferences (read here, changed on What Atlas knows),
what Atlas noticed from what they did with its cards with each line's record, and this week:
the Cards log's number and each change to what Atlas noticed, with Undo. Every change answers the
whole page as it now reads."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed
from atlas.config_proactivity import Bringing
from atlas.work_areas import WorkArea

# A lesson's section in what Atlas noticed (`memory.lessons.SECTIONS`).
type LessonSection = Literal["bring_less", "keep_bringing", "how_to_bring"]
# Who made a change to what Atlas noticed: its weekly review, Atlas in the user's chat at their
# word, or the user on this page.
type LessonChangeBy = Literal["review", "chat", "page", "offer"]
type LessonChangeOp = Literal["add", "update", "remove", "undo"]

_HH_MM = r"^([01][0-9]|2[0-3]):[0-5][0-9]$"


class WritingHours(BaseModel):
    """The hours of the user's day Atlas may write to them first, on their clock, 24-hour HH:MM;
    an end before the start runs past midnight."""

    model_config = ConfigDict(extra="forbid")

    start: str = Field(pattern=_HH_MM)
    end: str = Field(pattern=_HH_MM)


class BringingLesson(BaseModel):
    """One line of what Atlas noticed."""

    model_config = ConfigDict(extra="forbid")

    section: LessonSection
    # The line as stored, about "the user": its address for Remove and Correct.
    words: str
    # The line said to the user ("You leave CI failure mail alone").
    shown: str
    # Its record in words: "5 seen, 0 acted on, since Nov 3".
    record: str
    # Whether the user worded it, in chat or here.
    worded_by_user: bool


class LessonChange(BaseModel):
    """One change to what Atlas noticed this week, newest first."""

    model_config = ConfigDict(extra="forbid")

    id: str
    # Seconds since the epoch.
    at: float
    op: LessonChangeOp
    by: LessonChangeBy
    # The line it left, said to the user; for a remove, the line it took out.
    shown: str
    # An update's line before it, said to the user.
    was_shown: str | None
    why: str
    # False for an Undo, and for a change undone already.
    undoable: bool


class WeekNumbers(BaseModel):
    """The last seven days of the Cards log: the cards Atlas brought from its own work, those the
    user saw, those of the seen ones that asked something the user acted on (sent, edited and
    sent, answered), and those dismissed."""

    model_config = ConfigDict(extra="forbid")

    brought: int
    seen: int
    acted_on: int
    dismissed: int


class StandingCheck(BaseModel):
    """One standing check. One with an area is what the user asked that area's page to bring
    them (its Tune), at most one per area."""

    model_config = ConfigDict(extra="forbid")

    # The user's words, without the area's name and Tune's mark that lead its line in HEARTBEAT.md.
    check: str
    area: WorkArea | None


class BringingPage(BaseModel):
    """The whole page. A part that can't be read is None, never empty."""

    model_config = ConfigDict(extra="forbid")

    level: Bringing
    # None: any hour.
    hours: WritingHours | None
    # The user's own number, None when they gave none and `default_notifications_a_day` holds.
    notifications_a_day: int | None
    default_notifications_a_day: int
    standing_checks: list[StandingCheck]
    # Their Preferences, said to them; None when memory can't be read.
    preferences: list[str] | None
    # None when what Atlas noticed can't be read.
    lessons: list[BringingLesson] | None
    week: WeekNumbers
    changes: list[LessonChange]


class BringingReadParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BringingSetLevelParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    level: Bringing


class BringingSetWritingFirstParams(Keyed):
    """Both as the user now wants them: null hours is any hour, a null number Atlas's default."""

    model_config = ConfigDict(extra="forbid")

    hours: WritingHours | None
    notifications_a_day: int | None = Field(ge=0, le=100)


class BringingCheckParams(Keyed):
    """With an area, the check is that area's: adding one replaces the area's check."""

    model_config = ConfigDict(extra="forbid")

    check: str = Field(min_length=1, max_length=300)
    area: WorkArea | None = None


class BringingRemoveLessonParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    # The line's stored words (`BringingLesson.words`).
    line: str = Field(min_length=1)


class BringingCorrectLessonParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    line: str = Field(min_length=1)
    # The user's words for it, as they typed them over the line shown to them.
    words: str = Field(min_length=1, max_length=300)


class BringingUndoParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    change_id: str = Field(min_length=1)
