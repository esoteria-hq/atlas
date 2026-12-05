"""Docs as the side pane shows and saves them (.scratch/live-pages/issues/04)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed

type DocBy = Literal["atlas", "user"]


class DocParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str = Field(
        min_length=1,
        max_length=100,
        description="Any of the Doc's published files: its card in the chat names the Doc.",
    )


class DocView(BaseModel):
    """A Doc at its newest version, and who saved that version."""

    model_config = ConfigDict(extra="forbid")
    doc_id: str
    title: str
    version: int
    body: str
    by: DocBy
    updated_at: float


class DocGetResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    doc: DocView | None


class DocSaveParams(Keyed, DocParams):
    body: str = Field(max_length=200_000)
    version: int = Field(ge=1, description="The version the user's edit was made from.")


class DocSaveResult(BaseModel):
    """The Doc after the save; when another version landed since the one the edit was made from,
    `refused` says so in the user's words and the Doc is as it was (the edit isn't written)."""

    model_config = ConfigDict(extra="forbid")
    doc: DocView | None
    refused: str | None
