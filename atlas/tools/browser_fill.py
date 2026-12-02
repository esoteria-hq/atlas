"""`FillVaultLogin`: type a saved login into the page in front by its fill references, the model
never seeing a value. The engine finds each value in the Vault (`store.vault.login`), checks the
page in front is on one of that login's sites, and hands the values to the cloud computer's private
fill (`CloudComputer.private.fill`), in memory only; what comes back, and all the model reads, is a
receipt per field. Nothing is clicked: the model then submits with the page's own button, under
the usual rules (.scratch/cloud-computer-grok/spec.md, The Vault). Only a run the user is there
for fills one (`users_chat.user_is_there`): their own chat, or a login card's sign-in work their
Continue started; any other run is refused before a value leaves the Vault, whatever its toolset
offers (Routines and logins).

The chat shows the fill as a saved-login row (`saved_login_fills`, GLOSSARY: Saved-login row).
On a page whose origin isn't one the login is saved for, nothing is typed. In a login card's
sign-in work the model is told to ask with the Secure Form; in a chat the row asks the user
"Also use your … login on …?" and the run ends; their Allow adds the site to the login and fills
it, their Don't allow fills and saves nothing, and either carries the work on
(`api/saved_logins.py`; docs/adr/2026-11-02-cards-take-grok-bots-layout-in-atlas-look.md)."""

import json
import sqlite3
from collections.abc import Sequence
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from atlas.integrations.cloud_computer import (
    Asker,
    CloudComputer,
    CloudComputerError,
)
from atlas.integrations.cloud_computer_config import browser_configured
from atlas.integrations.cloud_computer_private_fill import (
    PrivateFieldFill,
    PrivateFillReceipt,
    PrivateValue,
)
from atlas.store import saved_login_rows, vault
from atlas.store.saved_login_rows import SavedLoginRow
from atlas.store.vault import NoSuchEntry, VaultUnavailable
from atlas.tools.cloud_computer_asks import STOPPED, Stopped, ask_cloud_computer
from atlas.tools.registry import (
    AsItRuns,
    Effects,
    FinishedCall,
    InARun,
    JsonObject,
    ToolContext,
    invalid_arguments,
    register,
    tool_error,
)
from atlas.tools.saved_login_fills import (
    asked_words,
    fill_showing,
    page_origin,
    show,
    site_words,
)
from atlas.tools.sign_in_order import SIGN_IN_ORDER
from atlas.tools.toolsets import LEAVE_LOGIN_CARD, REQUEST_USER_FORM
from atlas.tools.users_chat import in_users_chat, user_is_there
from atlas.vault_entries import LoginDetails, read_fill_reference

# Said before any value is read from the Vault: only a run the user is there for fills a saved
# login.
_NOT_HERE = (
    "Only the user's own chat, or a login card's sign-in after their Continue, fills a saved "
    "login, since the user is there to see it, so nothing was read from the Vault or typed. Work "
    f"nobody watches leaves a login card ({LEAVE_LOGIN_CARD}) and carries on; the card's own "
    "sign-in fills the login once the user continues it."
)
# A login card's sign-in on a page its login isn't saved for: no row asks there.
_NOT_SAVED_HERE = (
    "This login isn't saved for the page in front, so nothing was typed. Ask the user for the "
    f"login with {REQUEST_USER_FORM}."
)

_ONE_LOGIN = (
    "These fill references name more than one saved login, so nothing was typed: fill one login "
    "per call."
)
_NO_SITE = (
    "The page in front is on no website, so nothing was typed. Open the login's own site first."
)

_UNKNOWN = (
    "That isn't a fill reference the Vault holds, so nothing was typed. Call ListVaultEntries and"
    " give "
    "a login's fill_references written out exactly."
)


class FillField(BaseModel):
    """One value to type: a fill reference, and the field it goes in, named one way."""

    model_config = ConfigDict(extra="forbid")

    reference: Annotated[
        str,
        Field(
            min_length=1,
            max_length=100,
            description="A fill reference from ListVaultEntries, written out exactly.",
        ),
    ]
    ref: Annotated[
        int | None, Field(ge=1, description="The field's number from the page, the N in [N].")
    ] = None
    selector: Annotated[
        str | None, Field(min_length=1, max_length=500, description="A CSS selector.")
    ] = None
    label: Annotated[
        str | None,
        Field(
            min_length=1,
            max_length=200,
            description="The words of its label, aria-label or placeholder.",
        ),
    ] = None

    @model_validator(mode="after")
    def _one_target(self) -> Self:
        if sum(each is not None for each in (self.ref, self.selector, self.label)) != 1:
            raise ValueError("Name each field one way: ref, selector or label.")
        return self


class BrowserFillArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fields: Annotated[
        list[FillField],
        Field(
            min_length=1,
            max_length=10,
            description="Required. Each field to fill: the login's fill reference, written"
            " out exactly, and the field by its number (ref), selector or label.",
        ),
    ]


async def browser_fill(args: JsonObject, context: ToolContext) -> str:
    try:
        asked = BrowserFillArguments.model_validate(args)
    except ValidationError as error:
        return invalid_arguments(error)
    if not user_is_there(context):
        return tool_error(_NOT_HERE)
    try:
        found = [
            _fill_of(context.database, field, asked.fields[:number])
            for number, field in enumerate(asked.fields)
        ]
    except LookupError:
        return tool_error(_UNKNOWN)
    except VaultUnavailable as error:
        return tool_error(str(error))
    if len({entry_id for entry_id, _, _ in found}) > 1:
        return tool_error(_ONE_LOGIN)
    entry_id, login, _ = found[0]
    fills = [fill for _, _, fill in found]

    async def fill(
        computer: CloudComputer, asker: Asker
    ) -> PrivateFillReceipt | SavedLoginRow | str:
        origin = await page_origin(computer, asker)
        if not origin:
            return _NO_SITE
        if origin not in login.sites:
            if not in_users_chat(context):
                return _NOT_SAVED_HERE
            return _asked(context, asked, entry_id, login, origin)
        row = saved_login_rows.start(
            context.database,
            session_id=context.session_id,
            tool_call_id=context.tool_call_id,
            task_id=context.task.id if context.task else None,
            source="vault",
            vault_entry=entry_id,
            origin=origin,
            title=login_title(login),
            now=context.clock().timestamp(),
        )
        return await fill_showing(
            context.database, row, fills, computer, asker, lambda: context.clock().timestamp()
        )

    try:
        receipt = await ask_cloud_computer(context, fill)
    except CloudComputerError as error:
        return tool_error(str(error))
    except Stopped:
        return tool_error(STOPPED)
    if isinstance(receipt, str):
        return tool_error(receipt)
    if isinstance(receipt, SavedLoginRow):
        return json.dumps({SAVED_LOGIN_ASK: receipt.id, "message": asked_words(receipt)})
    return json.dumps(told_of_fill(receipt, asked.fields, fills), ensure_ascii=False)


def _asked(
    context: ToolContext,
    asked: BrowserFillArguments,
    entry_id: str,
    login: LoginDetails,
    origin: str,
) -> SavedLoginRow:
    """Ask the user before the login fills `origin`, a website it isn't saved for."""
    row = saved_login_rows.ask(
        context.database,
        session_id=context.session_id,
        tool_call_id=context.tool_call_id,
        task_id=context.task.id if context.task else None,
        vault_entry=entry_id,
        origin=origin,
        title=login_title(login),
        saved_for=login.sites,
        fields=[field.model_dump(exclude_none=True) for field in asked.fields],
        now=context.clock().timestamp(),
    )
    show(row)
    return row


# The result's key for an ask the run ends on (`registry._ends_run`).
SAVED_LOGIN_ASK = "saved_login_ask"


def login_title(login: LoginDetails) -> str:
    """What the user calls a login: its nickname, else its first site's host."""
    return login.nickname or site_words(login.sites[0])


def fills_for(database: sqlite3.Connection, fields: Sequence[FillField]) -> list[PrivateFieldFill]:
    """The fills for `fields`, their values read from the Vault again. Raises LookupError for a
    reference the Vault no longer holds, and VaultUnavailable."""
    return [_fill_of(database, field, fields[:number])[2] for number, field in enumerate(fields)]


def told_of_fill(
    receipt: PrivateFillReceipt, fields: Sequence[FillField], fills: Sequence[PrivateFieldFill]
) -> JsonObject:
    """What the model is told of a fill: each field's status by its reference, never a value."""
    references = {
        fill.id: field.reference.strip() for fill, field in zip(fills, fields, strict=True)
    }
    return _receipt(receipt, references)


def _fill_of(
    database: sqlite3.Connection, field: FillField, before: Sequence[FillField]
) -> tuple[str, LoginDetails, PrivateFieldFill]:
    """The login `field` names, by its Vault id, and its fill, asked for after `before`.
    LookupError for a reference the Vault doesn't hold."""
    named = read_fill_reference(field.reference)
    if named is None:
        raise LookupError(field.reference)
    entry_id, part = named
    try:
        login = vault.login(database, entry_id)
    except NoSuchEntry:
        raise LookupError(field.reference) from None
    fill = PrivateFieldFill(
        id=_fill_id(field, before),
        value=PrivateValue(login.value_of(part)),
        # The service types a password only into a password field.
        kind="username" if part == "username" else "password",
        ref=field.ref,
        selector=field.selector,
        label=field.label,
    )
    return entry_id, login, fill


def _fill_id(field: FillField, before: Sequence[FillField]) -> str:
    """The field's id on the fill: its reference, numbered when it came before (a sign-up's
    confirm-password field), since the cloud computer takes one id per field, in letters, digits
    and `_.-` only (`PrivateField.id`)."""
    reference = field.reference.strip()
    repeats = sum(each.reference.strip() == reference for each in before)
    return f"{reference}-{repeats + 1}" if repeats else reference


def _receipt(receipt: PrivateFillReceipt, references: dict[str, str]) -> JsonObject:
    fields = [
        {"reference": references.get(each.id, each.id), "status": each.status}
        | ({"reason": each.reason, "detail": each.detail} if each.status != "filled" else {})
        for each in receipt.fields
    ]
    filled = sum(each.status == "filled" for each in receipt.fields)
    message = (
        f"Filled {filled} of {len(fields)} sign-in fields."
        if filled < len(fields)
        else "Filled the sign-in fields."
    )
    return {
        "fields": fields,
        "message": message,
        "next": "Submit with the page's own sign-in button, then read the page to check it worked. "
        "The filled fields read as hidden until the page submits.",
    }


def _offered() -> bool:
    return browser_configured() and vault.available()


_DESCRIPTION = (
    "Type a login saved in the user's Vault into the page in front, by its fill references from "
    "ListVaultEntries, written out exactly: one field each, named by its number from the page"
    " (ref), a CSS selector or its visible label. Atlas never sees the values. Returns which "
    "fields were filled. On a page that isn't on one of the login's sites nothing is "
    "typed: the user is asked whether to also use the login there, and your turn ends; their "
    "answer comes back with the outcome. A confirm-password field takes the password reference "
    "again. It never clicks or "
    "submits: then press the page's own sign-in button with ClickElement. " + SIGN_IN_ORDER
)


def _ends_run(call: FinishedCall) -> bool:
    return SAVED_LOGIN_ASK in call.result


register(
    "FillVaultLogin",
    {
        "description": _DESCRIPTION,
        "parameters": BrowserFillArguments.model_json_schema(),
    },
    browser_fill,
    check_fn=_offered,
    ends_run=_ends_run,
    device="cloud computer",
    namespace="cloud-computer",
    step=("fill", "in a login from your Vault"),
    status="signing_in",
    # The user's sign-ins typed into a page, as Grok's helper fills a Vault login: the reviewer
    # reads the fill references and the site, never a value.
    effects=Effects(
        auto_review=AsItRuns(
            "types a login saved in the Vault into a website on the cloud computer"
        )
    ),
    # A saved login's ask before filling a website it isn't saved for: Allow or Don't allow.
    waits_on="answer",
    in_a_run=InARun(progress=True),
    screen="browser",
)
