"""Settings › Auto-review › Files on this computer: whether user-initiated chat may reach files
anywhere on disk on a self-hosted Windows or Linux engine (`files.whole_disk` in config.yaml, off
by default)."""

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed


class FilesReach(BaseModel):
    """Whether whole-disk chat reach is available on this engine and currently switched on."""

    model_config = ConfigDict(extra="forbid")

    available: bool = Field(
        description=(
            "True on a self-hosted Windows or Linux engine whose files the engine reads itself;"
            " false on a Mac or hosted server."
        )
    )
    whole_disk: bool = Field(
        description=(
            "True when user-initiated chat may search, list and read files anywhere on disk."
        )
    )
    computer: str | None = Field(
        default=None,
        description=(
            "What the user calls this computer (for example, 'computer' or 'PC') when available."
        ),
    )


class FilesReachGetParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FilesReachSetParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    whole_disk: bool
