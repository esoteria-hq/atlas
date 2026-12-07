"""Settings › Auto-review › Apps on your Mac (or PC): the apps the user pressed Always allow for
on a card asking to use an app on their computer, which Atlas uses without asking, each
removable."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed


class MacAppGrant(BaseModel):
    """One app the user always allows Atlas to use on their Mac."""

    model_config = ConfigDict(extra="forbid")

    bundle_id: str = Field(min_length=1)
    app: str = Field(description="Its name, as the card asking for it named it.")
    granted_at: float = Field(
        description="When the user pressed Always allow, in seconds since the epoch."
    )


# The computer whose apps Apps drives, as "your …" names it (`files_computer.apps_computer`).
type AppsComputer = Literal["Mac", "PC", "computer"]


class MacAppGrantsListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MacAppGrantsResult(BaseModel):
    """Every app the user always allows, by name."""

    model_config = ConfigDict(extra="forbid")

    apps: list[MacAppGrant]
    computer: AppsComputer | None = Field(
        description=(
            "Whose apps they are; None while no Mac or Windows app is the user's (Linux), "
            "where Settings shows no apps."
        )
    )


class MacAppGrantsRemoveParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    bundle_id: str = Field(min_length=1)
