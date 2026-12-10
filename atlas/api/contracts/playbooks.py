"""Wire contracts for adoptable Playbooks over the engine WebSocket."""

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.events import JsonValue
from atlas.api.contracts.request_keys import Keyed


class PlaybookSpecView(BaseModel):
    """Structured adoptable Playbook metadata from SKILL.md frontmatter."""

    model_config = ConfigDict(extra="forbid")
    default_schedule: str | None
    needs: list[str]
    preferences: list[str]
    never: list[str]
    getting_started: str
    starts_enabled: bool


class PlaybookView(BaseModel):
    """One adoptable Playbook skill with its current adoption status and live version."""

    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    description: str
    origin: str
    version: str
    include_tools: list[str]
    playbook: PlaybookSpecView
    adopted: bool
    routine_id: str | None = None
    enabled: bool | None = None
    preferences: dict[str, JsonValue] = Field(default_factory=dict[str, JsonValue])
    state: dict[str, JsonValue] = Field(default_factory=dict[str, JsonValue])


class PlaybookListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PlaybookListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    playbooks: list[PlaybookView]


class PlaybookInspectParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    playbook_id: str = Field(min_length=1, max_length=300)


class PlaybookInspectResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    playbook: PlaybookView
    instructions: str


class PlaybookAdoptParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    playbook_id: str = Field(min_length=1, max_length=300)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    schedule: str | None = Field(default=None, min_length=1, max_length=120)
    timezone: str | None = Field(default=None, min_length=1, max_length=120)
    preferences: dict[str, JsonValue] = Field(default_factory=dict[str, JsonValue])
    state: dict[str, JsonValue] = Field(default_factory=dict[str, JsonValue])
    activate: bool | None = None


class PlaybookAdoptResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    playbook_id: str
    routine_id: str
    name: str
    schedule: str | None
    enabled: bool
    version: str
    preferences: dict[str, JsonValue]
    state: dict[str, JsonValue]
    getting_started: str


class PlaybookConfigureParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    routine_id: str = Field(min_length=1, max_length=200)
    preferences: dict[str, JsonValue] | None = None
    state: dict[str, JsonValue] | None = None


class PlaybookConfigureResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    playbook_id: str
    routine_id: str
    preferences: dict[str, JsonValue]
    state: dict[str, JsonValue]
    updated_at: float


class PlaybookStatusParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PlaybookStatusEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    routine_id: str
    routine_name: str
    playbook_id: str
    playbook_name: str
    live_version: str
    enabled: bool
    schedule: str | None
    next_at: float | None
    preferences: dict[str, JsonValue]
    state: dict[str, JsonValue]
    adopted_at: float
    updated_at: float


class PlaybookStatusResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    adoptions: list[PlaybookStatusEntry]
    runs_last_hour: int
    max_runs_per_hour: int
