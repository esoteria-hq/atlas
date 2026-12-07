"""The user's Account as the gateway answers it, not the engine: `GET /account`, and signing its
Devices out (`POST /account/devices/<id>/sign-out`, `POST /account/sign-out-others`, `POST
/account/sign-out` for the Device asking); and the desktop app's own key, traded for the one-time
code its sign-in through the browser brought back (`POST /desktop/token`)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

type AccountDeviceKind = Literal["website", "desktop"]
type AccountProvider = Literal["google", "microsoft"]


class AccountDevice(BaseModel):
    """A browser or computer signed in to the Account. `here`: the Device asking."""

    model_config = ConfigDict(extra="forbid")
    id: str
    kind: AccountDeviceKind
    label: str = Field(
        description=(
            'What the user sees it called: "Chrome on a Mac", or the desktop\'s computer name.'
        )
    )
    signed_in_at: float = Field(description="Unix seconds.")
    last_seen: float
    here: bool


class AccountView(BaseModel):
    """`email`: the work email the Account signs in with; null for a profile made before
    Accounts that no admin gave one. `signed_in_with`: the provider whose sign-in holds it, null
    until its first, so onboarding can offer that mailbox first. `devices`: the one seen last
    first. `shared_key`: whether the key the profile was set up with before Devices still reaches
    it. `mac_app`: the download page of the Mac app on this server, null until one is published."""

    model_config = ConfigDict(extra="forbid")
    email: str | None
    signed_in_with: AccountProvider | None
    devices: list[AccountDevice]
    shared_key: bool
    mac_app: str | None


class AccountSignOutResult(BaseModel):
    """How many Devices were signed out."""

    model_config = ConfigDict(extra="forbid")
    signed_out: int


class DesktopTokenResult(BaseModel):
    """The desktop Device made for the computer that signed in, and its key, shown only here."""

    model_config = ConfigDict(extra="forbid")
    key: str
    device_id: str
