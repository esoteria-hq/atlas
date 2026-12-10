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
    heading: str = Field(description="At most 120 characters.")
    whose_move: OpenItemMove
    people: list[str] = Field(description="The people it names, as Atlas wrote them.")
    since: float = Field(description="When it was opened, Unix seconds.")
    deadline: float | None
    next_check: float | None = Field(
        description="When Atlas looks at it again; null while following it is paused or stopped."
    )
    area: WorkArea | None = Field(
        description="The work area of the task that started it; null for none."
    )
    session_id: str | None = Field(
        description="The chat the work that started it is for; null when no task started it."
    )


class OpenItemListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[OpenItemView]
    total: int
    next_offset: int | None = Field(description="Null on the last page.")


type OpenItemMatchKind = Literal["hybrid", "semantic", "lexical"]


class OpenItemSearchParams(BaseModel):
    """Find open items matching `query` by hybrid semantic and lexical relevance."""

    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=200)
    limit: int = Field(default=5, ge=1, le=50)
    include_closed: bool = False


class OpenItemSearchHit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item: OpenItemView
    score: float = Field(description="Relevance score; higher is closer.")
    matched_by: OpenItemMatchKind


class OpenItemSearchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hits: list[OpenItemSearchHit]
