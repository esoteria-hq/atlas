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
    # Of the list's kept rows, how many hold it, and how many there are.
    filled: int
    total: int
    # Atlas is filling it now: a spend the user approved on it is under way.
    filling: bool


class ProspectListView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    created_at: float
    # Its kept rows: the list's dropped rows are no longer the user's list.
    rows: int
    columns: list[ProspectColumnView]
    # The cards waiting on the user's yes to fill a column of it, oldest first.
    waiting_card_ids: list[str]


class ProspectListListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProspectListListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Newest first.
    lists: list[ProspectListView]


class ProspectSignalView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # The question research asked, its answer and why.
    question: str
    answer: str
    why: str
    # When it was found (Unix seconds); null for an answer found before Atlas kept the time.
    at: float | None


class ProspectRowView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Its place in the list, from 1.
    row: int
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
    # The page of kept rows, in list order, and how many kept rows the list has in all.
    rows: list[ProspectRowView]
    total: int
