"""The prospect lists Atlas fills, as Sales' list view reads them: each list's columns with how
full they are and which Atlas is filling now, and its kept rows with each row's signal."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.store.prospects import SheetColumn

# `given`: the person as the list's source found them; `filled`: Atlas fills it by a lookup;
# `signal`: what research answered about the row.
type ProspectColumnKind = Literal["given", "filled", "signal"]


class ProspectColumnView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: SheetColumn
    kind: ProspectColumnKind
    filled: int = Field(
        description="Of the list's kept rows, how many hold it, and how many there are."
    )
    total: int
    filling: bool = Field(
        description="Atlas is filling it now: a spend the user approved on it is under way."
    )


class ProspectListView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    created_at: float
    rows: int = Field(
        description="Its kept rows: the list's dropped rows are no longer the user's list."
    )
    columns: list[ProspectColumnView]
    waiting_card_ids: list[str] = Field(
        description="The cards waiting on the user's yes to fill a column of it, oldest first."
    )


class ProspectListListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProspectListListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lists: list[ProspectListView] = Field(description="Newest first.")


class ProspectSignalView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(description="The question research asked, its answer and why.")
    answer: str
    why: str
    at: float | None = Field(
        description=(
            "When it was found (Unix seconds); null for an answer found before Atlas kept the time."
        )
    )


class ProspectRowView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    row: int = Field(description="Its place in the list, from 1.")
    name: str
    title: str
    company: str
    place: str
    email: str
    phone: str
    signal: ProspectSignalView | None


class ProspectListRowsParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    list_id: str
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=200, ge=1, le=1000)


class ProspectListRowsResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rows: list[ProspectRowView] = Field(
        description=(
            "The page of kept rows, in list order, and how many kept rows the list has in all."
        ),
    )
    total: int
