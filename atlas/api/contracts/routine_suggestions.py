"""The routines Atlas suggests from what it found in the user's work, and the templates the
composer and the Routines page start one from, over the engine socket."""

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.financial import FinancialFigure
from atlas.api.contracts.request_keys import Keyed
from atlas.api.contracts.routines import RoutineTrigger
from atlas.work_areas import WorkArea


class RoutineSuggestionsParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    area: WorkArea | None = Field(
        default=None, description="Only this work area's suggestions; every area's when null."
    )


class RoutineSuggestionSubject(BaseModel):
    """A Rolodex page a suggestion's evidence names: a person or a company."""

    model_config = ConfigDict(extra="forbid")
    name: str
    page: str = Field(
        description="Its path in the Rolodex: `people/<slug>.md` or `companies/<slug>.md`."
    )


class RoutineSuggestionView(BaseModel):
    """A routine Atlas suggests from its fixed catalogue, while its evidence holds."""

    model_config = ConfigDict(extra="forbid")
    id: str
    area: WorkArea = Field(
        description=(
            "The work area whose page offers it; the routine its Add saves runs in that area."
        ),
    )
    name: str
    what: str = Field(description="What it does and when it runs, in the user's words.")
    cadence: str
    evidence: str = Field(
        description="What Atlas found in the user's work that earned it, in one sentence."
    )
    turns_on: str | None = Field(
        default=None,
        description=(
            'The built-in routine Add switches on instead of saving a new one ("brief:pre").'
        ),
    )
    subjects: list[RoutineSuggestionSubject] = Field(
        default_factory=list[RoutineSuggestionSubject],
        description=(
            "The people or companies the evidence names, most relevant first, three at most; "
            "empty when it names none (a pipeline read, a money app)."
        ),
    )
    figure: FinancialFigure | None = Field(
        default=None,
        description=(
            "What is at stake: the largest open deal with an amount behind the evidence, in its "
            "book and currency; null when no deal is behind it (a colleague's one-on-one) or "
            "none has an amount."
        ),
    )
    instruction: str | None = Field(
        default=None,
        description=(
            "The instruction its Add saves, which Change it first opens the composer with; its "
            "five-field cron, run in the user's time zone; and its first run if added now (Unix "
            "seconds). All null for one that `turns_on` a built-in: brief settings hold that "
            "one's timing, and its personal skill its workflow."
        ),
    )
    schedule: str | None = None
    next_at: float | None = None


class RoutineSuggestionsResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    suggestions: list[RoutineSuggestionView]


class RoutineTemplatesParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RoutineTemplateView(BaseModel):
    """A routine to start from, as the composer's Templates and the page's Ideas list it."""

    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    description: str = Field(description="When it runs and what you get, in under three lines.")
    instruction: str = Field(
        description=(
            "The sentence the composer opens with, when it runs said in front, and its "
            "five-field cron, run in the user's time zone."
        )
    )
    schedule: str
    needs: list[str] = Field(
        description=(
            "The apps its runs read or change: an app by its id, or email, calendar or crm for "
            "any app that holds those."
        )
    )
    fits: bool = Field(
        description="Every app it needs is connected, as `routine.save` checks a routine's."
    )
    uses: str | None = Field(
        default=None,
        description=(
            'The apps it uses in the user\'s words ("Calendar, Gmail"), each need by the '
            'connected app serving it, else by what it is ("CRM"); null when it needs no app.'
        ),
    )
    suggestion: RoutineSuggestionView | None = Field(
        default=None,
        description=(
            "Atlas's suggestion of the same work (of the same id, or Deals gone cold for Deals "
            "gone quiet), while its evidence holds."
        ),
    )
    done_by: str | None = Field(
        default=None,
        description=(
            'Atlas\'s own routine that does this work, by its id ("brief:pre" for Meeting prep): '
            "while it is on, the page leaves it out of its ideas."
        ),
    )


class RoutineTemplatesResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    templates: list[RoutineTemplateView]


class RoutineSuggestionParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    suggestion_id: str = Field(min_length=1, max_length=64)


class RoutineSuggestionAddParams(RoutineSuggestionParams):
    """A suggestion's Add, with the composer's draft when the user changed it first.

    Each field left out is kept as the suggestion has it; its description only while its
    instruction and trigger are. Refused for a suggestion that `turns_on` a built-in when any is
    given."""

    name: str | None = Field(default=None, min_length=1, max_length=80)
    instruction: str | None = Field(default=None, min_length=1, max_length=6000)
    description: str | None = Field(default=None, min_length=1, max_length=600)
    trigger: RoutineTrigger | None = None
