"""Open items on the wire: `open_item.list`, what Operations' `Open` draws of each. The items stay
Atlas's private record otherwise: no notes, sources, check reasons or history leave the engine,
and the list changes nothing."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.work_areas import WorkArea

# Whose the next step is: the user's, someone else's, Atlas's, or nobody's (waiting for a date or
# an event).
type OpenItemMove = Literal["user", "them", "atlas", "none"]


class OpenItemListParams(BaseModel):
    """The open items from `offset`, at most `limit`; with `area`, only that work area's."""

    model_config = ConfigDict(extra="forbid")
    area: WorkArea | None = None
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=25, ge=1, le=50)


class OpenItemView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    # At most 120 characters.
    heading: str
    whose_move: OpenItemMove
    # The people it names, as Atlas wrote them.
    people: list[str]
    # When it was opened, Unix seconds.
    since: float
    deadline: float | None
    # When Atlas looks at it again; null while following it is paused or stopped.
    next_check: float | None
    # The work area of the task that started it; null for none.
    area: WorkArea | None
    # The chat the work that started it is for; null when no task started it.
    session_id: str | None


class OpenItemListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[OpenItemView]
    total: int
    # Null on the last page.
    next_offset: int | None
