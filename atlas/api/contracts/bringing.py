"""Settings › What Atlas brings you: the user's one place for what Atlas brings them unasked"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from atlas.api.contracts.request_keys import Keyed
from atlas.config_proactivity import Bringing
from atlas.work_areas import WorkArea

type DecisionProvider = Literal["auto", "typesafe", "llm", "off"]
type EffectiveDecisionProvider = Literal["typesafe", "llm", "off"]
type WebhookMode = Literal["auto", "direct", "relay", "off"]
type EffectiveWebhookMode = Literal["hosted", "direct", "relay", "off"]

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
    words: str = Field(
        description='The line as stored, about "the user": its address for Remove and Correct.'
    )
    shown: str = Field(description='The line said to the user ("You leave CI failure mail alone").')
    record: str = Field(description='Its record in words: "5 seen, 0 acted on, since Nov 3".')
    worded_by_user: bool = Field(description="Whether the user worded it, in chat or here.")


class LessonChange(BaseModel):
    """One change to what Atlas noticed this week, newest first."""

    model_config = ConfigDict(extra="forbid")

    id: str
    at: float = Field(description="Seconds since the epoch.")
    op: LessonChangeOp
    by: LessonChangeBy
    shown: str = Field(
        description="The line it left, said to the user; for a remove, the line it took out."
    )
    was_shown: str | None = Field(description="An update's line before it, said to the user.")
    why: str
    undoable: bool = Field(description="False for an Undo, and for a change undone already.")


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

    check: str = Field(
        description=(
            "The user's words, without the area's name and Tune's mark that lead its line in "
            "HEARTBEAT.md."
        )
    )
    area: WorkArea | None


class BringingDecision(BaseModel):
    """Which classifier filters noisy app changes before waking Atlas."""

    model_config = ConfigDict(extra="forbid")

    provider: DecisionProvider
    effective: EffectiveDecisionProvider
    typesafe_configured: bool
    llm_checks: int = Field(
        default=0,
        description=(
            "Recent ambient event filter checks run through the main language model (excluding "
            "TypeSafe Jev and watched-item fast paths)."
        ),
    )


class BringingWebhooks(BaseModel):
    """Self-hosted real-time webhook routing status and saved settings; never returns tokens."""

    model_config = ConfigDict(extra="forbid")

    hosted: bool
    mode: WebhookMode
    effective: EffectiveWebhookMode
    public_url: str | None
    relay_url: str | None
    relay_token_set: bool
    relay_connected: bool
    restart_needed: bool


class BringingPage(BaseModel):
    """The whole page. A part that can't be read is None, never empty."""

    model_config = ConfigDict(extra="forbid")

    level: Bringing
    hours: WritingHours | None = Field(description="None: any hour.")
    notifications_a_day: int | None = Field(
        description=(
            "The user's own number, None when they gave none and "
            "`default_notifications_a_day` holds."
        )
    )
    default_notifications_a_day: int
    standing_checks: list[StandingCheck]
    preferences: list[str] | None = Field(
        description="Their Preferences, said to them; None when memory can't be read."
    )
    lessons: list[BringingLesson] | None = Field(
        description="None when what Atlas noticed can't be read."
    )
    week: WeekNumbers
    changes: list[LessonChange]
    decision: BringingDecision
    webhooks: BringingWebhooks
    card_valuation: bool = True
    automated_alerts: bool = False


class BringingReadParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BringingSetLevelParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    level: Bringing


class BringingSetCardValuationParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    enabled: bool


class BringingSetAutomatedAlertsParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    enabled: bool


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

    line: str = Field(min_length=1, description="The line's stored words (`BringingLesson.words`).")


class BringingCorrectLessonParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    line: str = Field(min_length=1)
    words: str = Field(
        min_length=1,
        max_length=300,
        description="The user's words for it, as they typed them over the line shown to them.",
    )


class BringingUndoParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    change_id: str = Field(min_length=1)


class BringingSetDecisionParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    provider: DecisionProvider


class BringingSetWebhooksParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    mode: WebhookMode
    public_url: str | None = None
    relay_url: str | None = None
    relay_token: SecretStr | None = None
    clear_relay_token: bool = False
