"""The password managers in the cloud computer's Chrome (1Password and Bitwarden), as the engine
reads them: whether each is installed, signed in, unlocked and set to stay unlocked (for a task's
browser started later) in the task's browser, connecting one, and which kinds of sign-in field a
manager's fill left holding a value. The service answers nothing of a manager's contents and no
value (`PasswordManagers` and `ManagerFill` in
`cloud_computer/cloud_computer/contracts_password_managers.py`).
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal, cast

from atlas.integrations.cloud_computer_answers import CloudComputerError
from atlas.integrations.cloud_computer_types import Asker

type ManagerName = Literal["1password", "bitwarden"]
MANAGER_NAMES: tuple[ManagerName, ...] = ("1password", "bitwarden")


@dataclass(frozen=True)
class ManagerStatus:
    """One manager in the task's browser; `connected`, `unlocked` and `stays_unlocked` are None
    when it didn't say. `stays_unlocked`: a task's browser started later finds it unlocked too, by
    the manager's own setting (Bitwarden's vault timeout Never; 1Password never does)."""

    name: ManagerName
    installed: bool
    connected: bool | None
    unlocked: bool | None
    stays_unlocked: bool | None


@dataclass(frozen=True)
class ManagerFill:
    """Whether the form's username, password, or one-time code fields hold a value after the
    manager's fill."""

    manager: ManagerName
    username: bool
    password: bool
    otp: bool = False


type Post = Callable[[str, Asker, dict[str, Any]], Awaitable[dict[str, Any]]]


class PasswordManagers:
    """The managers through the cloud computer's authenticated transport."""

    def __init__(self, post: Post) -> None:
        self._post = post

    async def status(self, asker: Asker) -> tuple[ManagerStatus, ...]:
        answer = await self._post("/browser/password-managers", asker, {})
        managers = answer.get("managers")
        if not isinstance(managers, list):
            raise CloudComputerError("The cloud computer answered no password managers.")
        return tuple(_status(each) for each in cast(list[dict[str, Any]], managers))

    async def connect(self, manager: ManagerName, asker: Asker) -> ManagerStatus:
        """Load `manager` into the task's browser and every later one, for the user to sign in
        to with Take over; its status now."""
        answer = await self._post("/browser/password-managers/connect", asker, {"manager": manager})
        return _status(answer)

    async def fill(self, manager: ManagerName, ref: int, asker: Asker) -> ManagerFill:
        """Have `manager` fill the sign-in form whose field is the page's numbered element `ref`;
        nothing is submitted."""
        answer = await self._post(
            "/browser/password-managers/fill", asker, {"manager": manager, "ref": ref}
        )
        return ManagerFill(
            manager=manager,
            username=answer.get("username") is True,
            password=answer.get("password") is True,
            otp=answer.get("otp") is True,
        )


def _status(answer: dict[str, Any]) -> ManagerStatus:
    name = answer.get("name")
    if name not in MANAGER_NAMES:
        raise CloudComputerError(f"The cloud computer answered a password manager {name!r}.")

    def said(key: str) -> bool | None:
        value = answer.get(key)
        return value if isinstance(value, bool) else None

    return ManagerStatus(
        name=name,
        installed=answer.get("installed") is True,
        connected=said("connected"),
        unlocked=said("unlocked"),
        stays_unlocked=said("stays_unlocked"),
    )
