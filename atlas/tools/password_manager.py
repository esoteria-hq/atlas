"""`UsePasswordManager`: the user's 1Password or Bitwarden in the cloud computer's browser. `status`
says of each manager whether it is installed, connected (signed in), unlocked in the task's
browser, and set to stay unlocked for later tasks' browsers (Bitwarden's vault timeout Never;
1Password always locks as its browser closes); `connect` loads one into the task's browser and
every later one, for the user to sign in to with Take over, and for Bitwarden asks them to choose
whether it stays unlocked; `fill` has a manager fill the sign-in form on the page in front. The
model reads which fields then hold a value, never a value or anything the manager holds
(`CloudComputer.password_managers`; .scratch/cloud-computer-grok/spec.md, Password managers).
The chat sees a fill as a saved-login row naming the manager (`saved_login_fills`), which never
says the username either.
Only the user's own current chat connects or fills; unattended continuations leave a login card.

Its description carries Grok Bot's sign-in rule for password managers (its sign-in skill, step 2):
at a username-and-password sign-in no Vault login fits, check the managers; follow a connected
one; offer to connect one only when the user has said they use it, and otherwise never mention
them."""

import asyncio
import json
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from atlas.integrations.cloud_computer import (
    Asker,
    CloudComputer,
    CloudComputerError,
    cloud_computer_configured,
)
from atlas.integrations.cloud_computer_password_managers import (
    ManagerFill,
    ManagerName,
    ManagerStatus,
)
from atlas.store import saved_login_rows
from atlas.tools.cloud_computer_asks import STOPPED, Stopped, ask_cloud_computer
from atlas.tools.registry import (
    AsItRuns,
    Effects,
    InARun,
    JsonObject,
    ToolContext,
    register,
    tool_error,
)
from atlas.tools.saved_login_fills import STOPPED_FILLING, page_origin, settle_showing, show
from atlas.tools.sign_in_order import SIGN_IN_ORDER
from atlas.tools.users_chat import in_users_chat

_NAMES = {"1password": "1Password", "bitwarden": "Bitwarden"}


class PasswordManagerArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Annotated[
        Literal["status", "connect", "fill"],
        Field(
            description="Required. status says what each manager is; connect starts the"
            " user's sign-in to one; fill has one fill this sign-in's login."
        ),
    ]
    manager: Annotated[
        Literal["1password", "bitwarden"] | None,
        Field(description="The manager to connect or fill with."),
    ] = None
    ref: Annotated[
        int | None,
        Field(
            ge=1,
            description="For fill: the number from the page, the N in [N], of the sign-in form's "
            "username, email or password field.",
        ),
    ] = None

    @model_validator(mode="after")
    def _complete(self) -> Self:
        if self.action != "status" and self.manager is None:
            raise ValueError(f"Say which manager to {self.action}: 1password or bitwarden.")
        if self.action == "fill" and self.ref is None:
            raise ValueError("Give the sign-in field's number from the page as ref.")
        return self


async def password_manager(args: JsonObject, context: ToolContext) -> str:
    try:
        asked = PasswordManagerArguments.model_validate(args)
    except ValidationError as error:
        return tool_error("; ".join(str(problem["msg"]) for problem in error.errors()))
    if asked.action != "status" and not in_users_chat(context):
        return tool_error(
            "Only the user's own chat connects or fills with a password manager. Work nobody "
            "watches leaves a login card (LeaveLoginCard) and carries on. Nothing was "
            "connected or filled."
        )

    async def ask(computer: CloudComputer, asker: Asker) -> str:
        managers = computer.password_managers
        if asked.action == "status":
            return json.dumps({"managers": [_shown(each) for each in await managers.status(asker)]})
        assert asked.manager is not None
        if asked.action == "connect":
            return _connected(await managers.connect(asked.manager, asker))
        assert asked.ref is not None
        return await _filled_showing(context, computer, asker, asked.manager, asked.ref)

    try:
        return await ask_cloud_computer(context, ask)
    except CloudComputerError as error:
        return tool_error(str(error))
    except Stopped:
        return tool_error(STOPPED)


def _shown(status: ManagerStatus) -> JsonObject:
    return {
        "name": status.name,
        "installed": status.installed,
        "connected": status.connected,
        "unlocked": status.unlocked,
        "stays_unlocked": status.stays_unlocked,
    }


def _connected(status: ManagerStatus) -> str:
    name = _NAMES[status.name]
    if not status.installed:
        return tool_error(f"{name} isn't on this cloud computer, so it can't be connected.")
    return json.dumps(
        {
            "manager": _shown(status),
            "next": f"Hand the screen to the user with RequestTakeOver (reason auth, instruction "
            f"'Sign in to {name}') so they sign in to {name} from its button in the browser's "
            f"toolbar. {_STAYING_UNLOCKED[status.name]} Then call UsePasswordManager with status "
            "after Hand back.",
        }
    )


# How each manager can stay unlocked for later tasks' browsers, by its own settings only; Atlas
# never carries a manager's unlock between browsers. See
# docs/adr/2026-10-29-password-managers-are-signed-in-once-for-every-task.md
_STAYING_UNLOCKED = {
    "bitwarden": "Say in the same reason that each new task's browser finds Bitwarden locked "
    "unless they set its Vault timeout to Never (Settings > Account security), which keeps its "
    "key on their cloud computer; it is their choice.",
    "1password": "1Password locks whenever its browser closes, so each new task's browser will "
    "ask them to unlock it with Take over; say so in the same reason.",
}


async def _filled_showing(
    context: ToolContext,
    computer: CloudComputer,
    asker: Asker,
    manager: ManagerName,
    ref: int,
) -> str:
    """The manager's fill, which the chat sees as a saved-login row: Filled once it filled a
    password, else Failed."""
    database, now = context.database, lambda: context.clock().timestamp()
    row = saved_login_rows.start(
        database,
        session_id=context.session_id,
        tool_call_id=context.tool_call_id,
        task_id=context.task.id if context.task else None,
        source=manager,
        vault_entry=None,
        origin=await page_origin(computer, asker),
        title=_NAMES[manager],
        now=now(),
    )
    show(row)
    try:
        fill = await computer.password_managers.fill(manager, ref, asker)
    except CloudComputerError as error:
        settle_showing(database, row, "failed", now(), str(error))
        raise
    except asyncio.CancelledError:
        settle_showing(database, row, "failed", now(), STOPPED_FILLING)
        raise
    if fill.password:
        settle_showing(database, row, "filled", now())
    else:
        settle_showing(
            database, row, "failed", now(), f"{_NAMES[manager]} filled no password here."
        )
    return _filled(fill)


def _filled(fill: ManagerFill) -> str:
    name = _NAMES[fill.manager]
    if not fill.password:
        return tool_error(
            f"{name} filled no password here: it isn't signed in, is locked, or holds no login "
            "for this site. Go on with the sign-in order: the Secure Form, then Take over."
        )
    # A list, as a "password" key would read as a secret to `text_security.redact`.
    filled = [kind for kind, held in (("username", fill.username), ("password", True)) if held]
    return json.dumps(
        {
            "filled": filled,
            "message": f"{name} filled the sign-in form.",
            "next": "Submit with the page's own sign-in button (ClickElement), then read the "
            "page to check it worked. The filled password reads as hidden until the page submits.",
        }
    )


def _offered() -> bool:
    return cloud_computer_configured()


_DESCRIPTION = (
    "The user's password manager (1Password or Bitwarden) in the cloud computer's browser. At a "
    "username-and-password sign-in where no Vault login fits, call it with status first: it says "
    "of each manager whether it is installed, connected (signed in), unlocked in this task's "
    "browser, and stays_unlocked: later tasks' browsers find it unlocked too (null: it didn't "
    "say). If one is connected, follow it: call fill with that manager "
    "and the number of the form's username, email or password field (ref); the manager fills its "
    "own login for this site and you learn only which fields now hold a value, never a value. "
    "Then press the page's own sign-in button. If it is connected but locked, hand the screen to "
    "the user with RequestTakeOver (reason auth) to unlock it, then fill; when Bitwarden's "
    "stays_unlocked is false, add to the instruction that setting its Vault timeout to Never"
    " (Settings "
    "> Account security) spares them this in later tasks. If none is "
    "connected, offer to connect one only when the user has said they use 1Password or "
    "Bitwarden; otherwise never mention password managers and go on with the Secure Form. Call "
    "connect only after the user agrees: the user then signs in to it with Take over, once for "
    "every later task. Nothing is submitted, and you never see what a manager holds. Returns, "
    "for status, each manager's state; for fill, which fields now hold a value. " + SIGN_IN_ORDER
)


def _status(arguments: JsonObject) -> bool:
    """Whether the call only asks each manager's status, which Auto Review leaves alone."""
    return arguments.get("action") == "status"


register(
    "UsePasswordManager",
    {
        "description": _DESCRIPTION,
        "parameters": PasswordManagerArguments.model_json_schema(),
    },
    password_manager,
    check_fn=_offered,
    device="cloud computer",
    namespace="cloud-computer",
    step=("check", "your password manager"),
    status="signing_in",
    effects=Effects(
        auto_review=AsItRuns(
            "has the user's password manager fill or connect on the cloud computer",
            only_looks=_status,
        )
    ),
    in_a_run=InARun(progress=True),
)
