"""`LeaveLoginCard`: what a routine's, Atlas's own or an event's run does when a site's sign-in
has run out and saved sign-ins don't pass it. Such a run never fills a Vault secret or shows a
Secure Form, since both need the user there, and never waits: it leaves one login card for its
routine and that site on Approvals (`store.login_cards`), reused while it is open, and finishes the
rest of its work (docs/specs/2026-10-29-cloud-computer.md, Routines and logins). And
`ReportSignedIn`: what the card's own sign-in work says once the page shows the site signed in,
which alone lets the card leave Approvals as that work finishes, and makes a password the user
typed there for a saved login the saved one (`store.vault.new_password_worked`)."""

import contextlib
import json
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from atlas.integrations.cloud_computer_config import browser_configured
from atlas.store import login_cards, vault
from atlas.store.vault import NoNewPassword, NoSuchEntry, VaultUnavailable
from atlas.tools import connect_first
from atlas.tools.registry import JsonObject, ToolContext, register, tool_error
from atlas.tools.toolsets import LEAVE_LOGIN_CARD, REPORT_SIGNED_IN

_CARRY_ON = (
    " Don't wait for it: carry on with the rest of the work without this site, and say in your "
    "result what was left for the sign-in."
)
_SAID = {
    "left": "Left a login card on Approvals: the user signs in to {origin} from it, and later "
    "runs start signed in.",
    "open": "The login card for {origin} is already on Approvals from an earlier run, so no "
    "other was left.",
    "dismissed": "The user dismissed the login card for {origin}, so no other was left.",
}


class LoginCardArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    address: Annotated[
        str,
        Field(
            min_length=1,
            max_length=2000,
            description="The sign-in page's address, as the address bar shows it.",
        ),
    ]


async def leave_login_card(args: JsonObject, context: ToolContext) -> str:
    try:
        asked = LoginCardArguments.model_validate(args)
    except ValidationError:
        return tool_error("Give the sign-in page's address as `address`.")
    if context.task is None:
        return tool_error("A login card belongs to a run's work, and this call has none.")
    if instead := connect_first.instead_of_signing_in(context, asked.address):
        return tool_error(instead)
    try:
        card = login_cards.leave(
            context.database, context.task, asked.address, now=context.clock().timestamp()
        )
    except ValueError as error:
        return tool_error(str(error))
    said = _SAID[card.left].format(origin=card.origin)
    return json.dumps(
        {"login_card": card.task_id, "message": said + _CARRY_ON},
        ensure_ascii=False,
    )


_DESCRIPTION = (
    "When a page on the cloud computer asks you to sign in and saved sign-ins didn't pass it, "
    "leave a login card for the site on Approvals instead of waiting: this run can't fill a "
    "password or any other secret, and can't show the user a form or hand them the Screen. Give "
    "the sign-in page's address. One card stays per site for this work, so calling it again "
    "while the card is open leaves no other. Returns whether a card was left, one was already "
    "open or the user dismissed it. Then carry on with everything that doesn't need the site, "
    "and say in your result what was left for the sign-in."
)


class SignedInArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


def report_signed_in(args: JsonObject, context: ToolContext) -> str:
    try:
        SignedInArguments.model_validate(args)
    except ValidationError:
        return tool_error("ReportSignedIn takes no arguments.")
    task = context.task
    now = context.clock().timestamp()
    if task is None or not login_cards.mark_signed_in(context.database, task.id, now=now):
        return tool_error("Only a login card's own sign-in work reports its site signed in.")
    # The sign-in worked, so a password the user typed for a saved login here is the one to keep.
    with contextlib.suppress(VaultUnavailable):
        for entry_id in vault.new_passwords_held_in(context.database, context.session_id, now=now):
            with contextlib.suppress(NoNewPassword, NoSuchEntry):
                vault.new_password_worked(
                    context.database, entry_id, session_id=context.session_id, now=now
                )
    return json.dumps(
        {
            "signed_in": True,
            "message": "Kept: the login card leaves Approvals once you finish. Finish with one "
            "sentence.",
        }
    )


_SIGNED_IN = (
    "Say that the sign-in page now shows the user signed in, read from the page itself after "
    "their login, a code or their Hand back (or found signed in already). Call it only then: "
    "without it the login card stays on Approvals when you finish, so never call it for a sign-in "
    "that failed or that the user dismissed. Not for any run but the login card's own sign-in "
    "work. Returns that the card leaves Approvals once you finish."
)

register(
    REPORT_SIGNED_IN,
    {"description": _SIGNED_IN, "parameters": SignedInArguments.model_json_schema()},
    report_signed_in,
    check_fn=browser_configured,
    device="cloud computer",
    namespace="atlas",
    step=("check", "that you are signed in"),
    status="signing_in",
)

register(
    LEAVE_LOGIN_CARD,
    {"description": _DESCRIPTION, "parameters": LoginCardArguments.model_json_schema()},
    leave_login_card,
    check_fn=browser_configured,
    device="cloud computer",
    namespace="atlas",
    step=("make", "a card on Approvals for you to sign in"),
    status="signing_in",
)
