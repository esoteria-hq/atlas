"""Hosted MCP setup and management contracts; only setup requests carry credentials."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.events import JsonValue
from atlas.api.contracts.request_keys import Keyed
from atlas.work_areas import AppCategory

type McpAuth = Literal["anonymous", "bearer", "oauth"]
type McpTransport = Literal["http", "stdio"]
# An app's business category, as Connectors groups apps (`atlas.work_areas`).
type BusinessCategory = AppCategory


class McpToolView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    description: str
    input_schema: dict[str, JsonValue]
    digest: str
    enabled: bool
    app: str = Field(
        default="",
        description='The `ui://` MCP App its answers show in, as a card in the chat; "" for none.',
    )


class McpConnectionView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    url: str
    auth: McpAuth
    state: str
    problem: str | None
    generation: int
    revision: int
    tools: list[McpToolView]
    checked_at: float
    preset_id: str | None = None
    transport: McpTransport | None = None
    command: str = ""
    args: list[str] = Field(default_factory=list)
    env_keys: list[str] = Field(default_factory=list)


class McpStartParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=100)
    url: str = Field(default="", max_length=2048)
    auth: McpAuth = "anonymous"
    token: str | None = Field(default=None, max_length=16384, repr=False)
    connection_id: str | None = None
    preset_id: str | None = Field(default=None, max_length=200)
    relay_port: int | None = Field(default=None, ge=1, le=65535)
    transport: McpTransport = "http"
    command: str | None = Field(default=None, max_length=512)
    args: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict, repr=False)


class McpStartResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    attempt_id: str
    tools: list[McpToolView]
    authorization_url: str | None = None
    sign_in_host: str | None = None
    ready: bool
    problem: str | None = None


class McpAttemptParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    attempt_id: str


class McpAttemptChangeParams(Keyed, McpAttemptParams):
    """McpAttemptParams for a method that changes something: with its request key."""


class McpConnectParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    attempt_id: str
    selected_tools: list[str]


class McpConnectionParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    connection_id: str


class McpUpdateParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    connection_id: str
    name: str | None = Field(default=None, min_length=1, max_length=100)
    selected_tools: list[str] | None = None
    expected_revision: int | None = None


class McpConnectionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    connection: McpConnectionView


class McpListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    connections: list[McpConnectionView]


class McpEmpty(BaseModel):
    model_config = ConfigDict(extra="forbid")


class McpPresetView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    service_id: str
    name: str
    url: str
    auth: McpAuth
    category: str
    business: BusinessCategory = Field(
        description=(
            "The business category Connectors files it under and its cards' area follows "
            "(`work_areas.hosted_category`), so the two never disagree."
        )
    )
    about: str
    advertised_scopes: list[str]
    offered: bool
    problem: str | None
    checks_meeting_notes: bool = Field(
        description=(
            "A Meeting-notes app (its catalog entry names `meeting_notes`): Atlas checks "
            "it on its own after an outside meeting it didn't record, which its Connect "
            "dialog says."
        )
    )


class McpCatalogResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    presets: list[McpPresetView]
