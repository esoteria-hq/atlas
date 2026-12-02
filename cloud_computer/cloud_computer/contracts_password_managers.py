"""The password managers' status and fill, as the engine asks for them: whether each is installed,
signed in, unlocked and set to stay unlocked in the task's browser, and which kinds of sign-in
field a manager's fill left holding a value. Nothing of a manager's contents, and no value, is in
either."""

from typing import Literal

from pydantic import Field

from cloud_computer.contracts_base import BrowserRequest
from cloud_computer.contracts_base import Contract as _Contract

type ManagerName = Literal["1password", "bitwarden"]


class ManagerStatus(_Contract):
    """One manager in the task's browser. `connected` (signed in) and `unlocked` are None when
    the manager didn't say: Atlas can't tell, so trying its fill is how to find out.
    `stays_unlocked`: a task's browser started later finds it unlocked too, by the manager's own
    setting (Bitwarden's vault timeout Never; 1Password never does)."""

    name: ManagerName
    installed: bool
    connected: bool | None
    unlocked: bool | None
    stays_unlocked: bool | None


class PasswordManagers(_Contract):
    managers: list[ManagerStatus]


class ManagerFillRequest(BrowserRequest):
    """Have `manager` fill the sign-in form whose field is the snapshot's numbered element `ref`."""

    manager: ManagerName
    ref: int = Field(strict=True, ge=1, le=2**53 - 1)


class ManagerFill(_Contract):
    """Whether, after the manager's fill, the form's username field and its password field hold a
    value: never what they hold."""

    manager: ManagerName
    username: bool
    password: bool


class ManagerConnectRequest(BrowserRequest):
    """Connect `manager`: load it into this browser and every task's, for the user to sign in."""

    manager: ManagerName
