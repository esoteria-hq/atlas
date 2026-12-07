"""Settings › Auto-review › Texts: which texts from the user's Mac go with no card. The allowed
recipients (each added by Always allow on a text card, each removable) and Send texts without
asking, off by default."""

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed


class AllowedRecipient(BaseModel):
    """One person Atlas texts without asking first."""

    model_config = ConfigDict(extra="forbid")

    handle: str = Field(
        min_length=1, description="Their phone number or email, as their one-to-one sends to them."
    )
    name: str = Field(description="Their name, as the text card named the conversation.")
    allowed_at: float = Field(
        description=(
            "When the text whose Always allow added them went, in seconds since the epoch."
        )
    )


class TextSends(BaseModel):
    """How texts go: with no card for everyone (`without_asking`), else for the allowed
    recipients, by name."""

    model_config = ConfigDict(extra="forbid")

    without_asking: bool
    allowed_recipients: list[AllowedRecipient]


class TextSendsReadParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TextSendsWithoutAskingParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    on: bool


class TextSendsRemoveParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    handle: str = Field(min_length=1)
