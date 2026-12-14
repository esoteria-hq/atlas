"""Docs as the side pane shows and saves them."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed
from atlas.api.contracts.version_diff import VersionDiffResult

type DocBy = Literal["atlas", "user"]


class DocParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: str = Field(
        min_length=1,
        max_length=100,
        description="Any of the Doc's published files: its card in the chat names the Doc.",
    )


class DocGetParams(DocParams):
    version: int | None = Field(
        default=None,
        ge=1,
        description="Specific version to read; null returns the newest version.",
    )


class DocView(BaseModel):
    """A Doc at a version, and who saved that version."""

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


class DocVersionEntry(BaseModel):
    """One saved version in a Doc's history."""

    model_config = ConfigDict(extra="forbid")
    version: int
    by: DocBy
    updated_at: float


class DocVersionsResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    doc_id: str | None
    versions: list[DocVersionEntry]


class DocDiffParams(DocParams):
    from_version: int = Field(ge=1)
    to_version: int = Field(ge=1)


class DocDiffResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    diff: VersionDiffResult | None


class DocSaveParams(Keyed, DocParams):
    body: str = Field(max_length=200_000)
    version: int = Field(ge=1, description="The version the user's edit was made from.")


class DocSaveResult(BaseModel):
    """The Doc after the save; when another version landed since the one the edit was made from,
    `refused` says so in the user's words and the Doc is as it was (the edit isn't written)."""

    model_config = ConfigDict(extra="forbid")
    doc: DocView | None
    refused: str | None
