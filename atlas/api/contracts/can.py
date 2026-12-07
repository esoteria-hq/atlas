"""What Atlas can start in a work area: the area page's starts, words the skill-picking eval proves
start a kind of work (`atlas/work_area_starters.json`), each with when it came to Atlas, when the
user last started a chat with it and whether they pinned it. Pins are the profile's, four an area
at most, so they follow the user to any Mac."""

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.custom_mcp import BusinessCategory
from atlas.api.contracts.request_keys import Keyed
from atlas.work_areas import WorkArea


class CanListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    area: WorkArea


class CanPinParams(Keyed):
    """The start `id` on `area`'s page."""

    area: WorkArea
    id: str = Field(min_length=1, max_length=200)


class CanStart(BaseModel):
    """Words that start a kind of work, resting on one skill (by its name)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    skill: str
    title: str
    say: str = Field(description="A whole sentence, or the first words of one ending in a space.")
    whole: bool = Field(
        description="True: `say` starts at once. False: it waits for the user to finish it."
    )
    ends: list[str] | None = Field(
        description=(
            "Where a whole `say` may stop on a key when it doesn't fit, longest first; null for "
            "none."
        )
    )
    kind: str = Field(description="Its kind, a tab of the area's Start something.")
    acts: bool = Field(
        description="It acts in another app, so pressed it fills the box and waits for Return."
    )
    needs: BusinessCategory | None = Field(
        description="It needs an app of this category connected; null for none."
    )
    app: str | None = Field(description="The one app it needs, by connector id; null for none.")
    mark: str | None = Field(description="Its own glyph's name; null wears its kind's.")
    added_at: float = Field(
        description="When it came to Atlas, epoch seconds (midnight UTC of its day)."
    )
    last_used_at: float | None = Field(
        description="When the newest chat started with it began, epoch seconds; null when none was."
    )
    pinned: bool


class CanListResult(BaseModel):
    """The area's starts: the pinned first, in the order pinned, then the table's order."""

    model_config = ConfigDict(extra="forbid")

    starts: list[CanStart]
