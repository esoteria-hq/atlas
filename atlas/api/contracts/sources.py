"""Observation capability and health, separate from an account's connectivity."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.connections import KeyProvider, Provider
from atlas.api.contracts.device import DeviceConnector
from atlas.integrations.sign_out_reasons import SignOutReason

type SourceProvider = Provider | KeyProvider | DeviceConnector
type SourceTransport = Literal["push", "incremental", "scoped", "device", "none", "unavailable"]
type SourceState = Literal[
    "needs_setup", "monitoring", "paused", "interrupted", "unavailable", "none"
]


type SourceVerification = Literal["documented", "unverified", "on_demand"]


class SourceProduct(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product: str
    events: list[str]
    grants: list[str]
    reads: list[str]
    setup: list[str]
    gaps: list[str]
    verification: SourceVerification
    references: list[str] = Field(default_factory=list[str])


class SourceCapability(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: SourceProvider
    transport: SourceTransport
    reason: str
    products: list[str] = Field(default_factory=list[str])
    details: list[SourceProduct] = Field(default_factory=list[SourceProduct])


class SourceHealth(BaseModel):
    model_config = ConfigDict(extra="forbid")

    connection_id: str
    provider: SourceProvider
    product: str
    state: SourceState
    reason: str
    last_observed_at: float | None = None
    pending: int = 0
    sign_out_reason: SignOutReason | None = None
    blocked_products: list[str] = Field(default_factory=list[str])


class SourceListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    catalogue: list[SourceCapability]
    connections: list[SourceHealth]
