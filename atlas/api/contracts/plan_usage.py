"""How much of the user's plans is used, and what their own key spent (`model_key.usage`)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.model_key import SubscriptionName

# What a plan does for the user: runs their chats, takes over at its limit, or runs only a coding
# program.
type PlanRole = Literal["primary", "backup", "program"]


# A plan of the user's Atlas can ask about; Gemini's runs only Antigravity.
type UsagePlan = SubscriptionName | Literal["gemini"]


class ModelKeyUsageParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    programs: list[UsagePlan] = Field(
        default_factory=list[UsagePlan],
        description="Plans whose own program works in an Atlas Code chat, connected or not.",
    )


class PlanWindowView(BaseModel):
    """One limit of a plan, by the name the user knows it by, when it starts again (None: the plan
    didn't say), and the one model it is for (None: every model)."""

    model_config = ConfigDict(extra="forbid")

    label: str
    used_percent: float = Field(ge=0, le=100)
    resets_at: float | None
    model: str | None = None


class PlanUsageView(BaseModel):
    """A plan's limits. With no windows, its program couldn't say how much is used, which is never
    the same as none. `read_at` is when it said so, older than a minute only when it can't be asked
    now. `limited_until`: Atlas met the plan's limit and works without it until then."""

    model_config = ConfigDict(extra="forbid")

    name: UsagePlan
    role: PlanRole
    windows: list[PlanWindowView]
    read_at: float | None
    limited_until: float | None


class KeySpendView(BaseModel):
    """What the user's own key spent in the last 24 hours, and the most they let it (None: no cap),
    in dollars."""

    model_config = ConfigDict(extra="forbid")

    shown: str
    today_usd: float
    daily_cap_usd: float | None


class ModelKeyUsageView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plans: list[PlanUsageView]
    key: KeySpendView | None
