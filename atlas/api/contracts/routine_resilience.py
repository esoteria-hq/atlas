"""Contracts for routine resilience pre-flight checks, source health, and self-retirement."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed

type PreflightBlockerKind = Literal[
    "missing_connector",
    "reconnect_required",
    "local_device_offline",
    "warning",
]
type SourceHealthStatus = Literal[
    "healthy",
    "backoff",
    "isolated",
    "paused_recommended",
    "needs_reconnect",
]


class PreflightRequest(BaseModel):
    """Input to `routine.preflight` before saving or running a routine."""

    model_config = ConfigDict(extra="forbid")
    instruction: str = Field(min_length=1, max_length=6000)
    declared_sources: list[str] = Field(default_factory=list)
    local_mac_connected: bool = True


class PreflightBlocker(BaseModel):
    """One missing connector, reconnect requirement, or offline local-device issue."""

    model_config = ConfigDict(extra="forbid")
    kind: PreflightBlockerKind
    connector_id: str
    label: str
    message: str


class PreflightResult(BaseModel):
    """Connector readiness report returned by `routine.preflight`."""

    model_config = ConfigDict(extra="forbid")
    ready: bool
    missing_connectors: list[str]
    needs_local_device: bool
    blockers: list[PreflightBlocker]
    warnings: list[str]


class RoutineResilienceStatusParams(BaseModel):
    """Input to `routine.resilience_status` for one saved routine."""

    model_config = ConfigDict(extra="forbid")
    routine_id: str = Field(min_length=1, max_length=128)


class SourceHealthView(BaseModel):
    """Per-source backoff, isolation, and reconnect state for a routine."""

    model_config = ConfigDict(extra="forbid")
    source_key: str
    status: SourceHealthStatus
    consecutive_blocks: int
    consecutive_transient: int
    backoff_until: float | None = None
    isolated_reason: str | None = None
    last_error: str = ""
    updated_at: float


class RoutineResilienceResult(BaseModel):
    """Aggregated source health and pause recommendations for one routine."""

    model_config = ConfigDict(extra="forbid")
    routine_id: str
    auto_pause_recommended: bool
    pause_notice: str = ""
    needs_reconnect: bool
    active_sources: list[str]
    isolated_sources: list[str]
    sources: list[SourceHealthView]


class RoutineSelfDeleteParams(Keyed):
    """Input to `routine.self_delete` for cleanly retiring an ephemeral routine."""

    model_config = ConfigDict(extra="forbid")
    routine_id: str = Field(min_length=1, max_length=128)
    reason: str = Field(default="Ephemeral watch completed", max_length=500)


class RoutineSelfDeleteResult(BaseModel):
    """Outcome of retiring an ephemeral routine via `routine.self_delete`."""

    model_config = ConfigDict(extra="forbid")
    routine_id: str
    deleted: bool
    already_deleted: bool
    reason: str
    deleted_at: float
