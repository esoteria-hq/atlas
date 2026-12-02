"""Settings › Auto-review › Apps on your Mac: the apps the user pressed Always allow for on a card
asking to use an app on their Mac, which Atlas uses without asking, each removable."""

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed


class MacAppGrant(BaseModel):
    """One app the user always allows Atlas to use on their Mac."""

    model_config = ConfigDict(extra="forbid")

    bundle_id: str = Field(min_length=1)
    # Its name, as the card asking for it named it.
    app: str
    # When the user pressed Always allow, in seconds since the epoch.
    granted_at: float


class MacAppGrantsListParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MacAppGrantsResult(BaseModel):
    """Every app the user always allows, by name."""

    model_config = ConfigDict(extra="forbid")

    apps: list[MacAppGrant]


class MacAppGrantsRemoveParams(Keyed):
    model_config = ConfigDict(extra="forbid")

    bundle_id: str = Field(min_length=1)
