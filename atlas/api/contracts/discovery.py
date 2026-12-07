"""First-discovery progress and source-backed findings, separate from connection health."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed

type DiscoveryState = Literal[
    "excluded", "waiting", "investigating", "ready", "empty", "partial", "retry", "paused"
]


class DiscoveryParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


type FindingKind = Literal["request", "promise", "stalled"]


class DiscoveryFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: str | None
    connection_id: str
    thread_id: str
    message_id: str
    kind: FindingKind
    quote: str
    published_at: float
    seen_at: float | None


class DiscoveryAccount(BaseModel):
    model_config = ConfigDict(extra="forbid")

    connection_id: str
    address: str
    checked: int
    complete: bool
    problem: str | None


class DiscoveryStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: DiscoveryState
    started_at: float | None = None
    window_after: float | None = None
    first_card_at: float | None = None
    target_at: float | None = None
    findings: list[DiscoveryFinding] = Field(default_factory=list[DiscoveryFinding])
    accounts: list[DiscoveryAccount] = Field(default_factory=list[DiscoveryAccount])


class DiscoverySeenParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    task_id: str = Field(min_length=1, max_length=200)


class DiscoverySeenResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recorded: bool
