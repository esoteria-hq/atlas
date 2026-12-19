"""On-demand Obsidian vault requests and local connection state, shared with the desktop."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

type ObsidianOperation = Literal["create", "append", "edit"]


class ObsidianDiscoveredVault(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    path: str
    open: bool = False


class ObsidianConnectionState(BaseModel):
    model_config = ConfigDict(extra="forbid")
    connected: bool
    vault: str | None
    problem: str | None
    discovered: list[ObsidianDiscoveredVault] = Field(default_factory=list[ObsidianDiscoveredVault])


class ObsidianSearchParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str
    limit: Annotated[int, Field(ge=1, le=50)]
    cursor: str | None
    vault_id: str | None = None
    modified_after: str | None = None


class ObsidianFound(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str
    modified: str
    snippet: str


class ObsidianSearchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vault_id: str
    vault: str
    notes: list[ObsidianFound]
    more: bool
    next_cursor: str | None


class ObsidianReadParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str
    vault_id: str | None = None


class ObsidianReadResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vault_id: str
    vault: str
    path: str
    text: str
    fingerprint: str


class ObsidianWriteParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str
    vault_id: str
    operation: ObsidianOperation
    text: str
    old_text: str | None
    fingerprint: str | None


class ObsidianWriteResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vault_id: str
    path: str
    fingerprint: str
