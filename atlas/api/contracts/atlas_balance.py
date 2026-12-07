"""The user's Atlas balance on the wire (`balance.read`), in exact millionths of a dollar.

What is available for Atlas-supplied sales work, what open holds set aside, and every entry, the
newest written first."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# grant: adds to the balance. hold: sets a Sales quote's maximum aside. charge: what one lookup or
# order cost, inside its quote's hold. release: what the settled quote gave back.
type BalanceEntryKind = Literal["grant", "hold", "charge", "release"]


class BalanceReadParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BalanceEntry(BaseModel):
    """One dated entry of the Atlas balance."""

    model_config = ConfigDict(extra="forbid")
    id: str
    kind: BalanceEntryKind
    amount_micro_usd: int = Field(
        description=(
            "Millionths of a dollar, never negative (1000000 is $1.00): the kind says "
            "which way it moves the balance. Every kind but a charge is whole cents."
        )
    )
    at: float = Field(description="Unix seconds.")
    quote_id: str | None = Field(
        description="The Sales quote it belongs to; null only for a grant."
    )


class AtlasBalance(BaseModel):
    """`available_micro_usd`: grants − charges − open holds, always whole cents.
    `held_micro_usd`: what open holds set aside. `entries`: the newest written first."""

    model_config = ConfigDict(extra="forbid")
    available_micro_usd: int
    held_micro_usd: int
    entries: list[BalanceEntry]
