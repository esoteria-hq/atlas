"""Wire contracts for global emergency stop and rolling USD spend caps over `/ws`."""

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed


class SafetyState(BaseModel):
    """Current emergency stop state alongside rolling hourly and daily USD spend totals and caps."""

    model_config = ConfigDict(extra="forbid")
    active: bool
    reason: str
    engaged_at: float | None
    engaged_by: str
    released_at: float | None
    hourly_spent_usd: float
    hourly_cap_usd: float | None
    daily_spent_usd: float
    daily_cap_usd: float | None


class SafetyReadParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SafetyEmergencyStopParams(Keyed):
    """Engage the global emergency stop with an optional human-readable reason."""

    model_config = ConfigDict(extra="forbid")
    reason: str = Field(default="", max_length=240)


class SafetyEmergencyStopResult(SafetyState):
    """Updated emergency stop state plus how many queued tasks and live runs were halted."""

    stopped_tasks: int = 0
    stopped_live_runs: int = 0


class SafetyEmergencyResumeParams(Keyed):
    """Release the global emergency stop so Atlas can run again."""

    model_config = ConfigDict(extra="forbid")


class SafetySetSpendCapsParams(Keyed):
    """Persist rolling hourly and daily USD spend caps; null clears a cap."""

    model_config = ConfigDict(extra="forbid")
    hourly_cap_usd: float | None = Field(default=None, gt=0, le=10_000)
    daily_cap_usd: float | None = Field(default=None, gt=0, le=100_000)
