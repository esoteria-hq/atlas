"""Durable user-managed references (links, uploaded files, and pasted text) under What Atlas
knows."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed

type ReferenceKind = Literal["link", "file", "text"]


class ReferenceView(BaseModel):
    """One saved reference as What Atlas knows displays it."""

    model_config = ConfigDict(extra="forbid")
    id: str
    kind: ReferenceKind
    title: str
    url: str | None
    note: str
    topics: list[str]
    file_name: str | None
    bytes: int
    created_at: float
    updated_at: float
    preview: str | None = None


class ReferenceListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ReferenceListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    references: list[ReferenceView]


class ReferenceAddParams(Keyed):
    """Add one link, pasted text, or uploaded file."""

    kind: ReferenceKind
    title: str
    url: str | None = None
    text: str | None = None
    file_name: str | None = None
    file_base64: str | None = None
    note: str = ""
    topics: list[str] = Field(default_factory=list)


class ReferenceAddResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reference: ReferenceView


class ReferenceRemoveParams(Keyed):
    """Remove one saved reference by id."""

    id: str


class ReferenceRemoveResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    removed: bool


class ReferenceReadParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str


class ReferenceReadResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reference: ReferenceView
    content: str | None = None
    is_binary: bool = False
