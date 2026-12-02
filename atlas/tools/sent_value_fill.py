"""`FillSentValue`: type a password, code or username the user sent in this chat into its field on
the site they sent it for, as Grok Bot's helper types a value "the user sent in chat" (the sign-in
order's first step, `sign_in_order.SIGN_IN_ORDER`). The cloud computer refuses the model's own
typing into a credential field, so the value goes through its private fill instead: a password only
into a password field, on the page's origin, checked again there; only a receipt per field comes
back. The engine first finds every value in the user's own words in this chat, so a value a page,
email or tool wrote is never typed as theirs, and only the user's own chat fills one
(`users_chat.in_users_chat`). Every secret it typed is masked from then on in everything Atlas
reads or keeps (`credential_values.remember`): the model reads the user's message with it blanked
(docs/guides/tools/vault.md)."""

import json
import sqlite3
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from atlas.credential_values import remember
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
from atlas.tools.cloud_computer_asks import STOPPED, Stopped, ask_cloud_computer
from atlas.tools.registry import (
    AsItRuns,
    Effects,
    InARun,
    JsonObject,
    ToolContext,
    invalid_arguments,
    register,
    tool_error,
)
from atlas.tools.saved_login_fills import page_origin
from atlas.tools.sign_in_order import SIGN_IN_ORDER
from atlas.tools.toolsets import REQUEST_USER_FORM
from atlas.tools.users_chat import in_users_chat
from atlas.web_origins import web_origin

type SentKind = Literal["username", "password", "otp", "other_secret"]

_NOT_HERE = (
    "Only the user's own chat types a value they sent, since they are there to see it, so "
    "nothing was typed."
)
_NOT_SENT = (
    "That value isn't in what the user sent in this chat, written out exactly, so nothing was "
    "typed. Only a value the user sent in this chat goes in this way; ask with "
    f"{REQUEST_USER_FORM}."
)
# The user's own words in the chat: not Atlas's carried in, nor a compression summary.
_USERS_WORDS = (
    "SELECT content FROM messages WHERE session_id=? AND role='user' AND active=1 AND summary=0 "
    "AND NOT COALESCE(json_extract(display_metadata,'$.from_atlas'),0)"
)


class SentField(BaseModel):
    """One value the user sent, and the field it goes in, named one way."""

    model_config = ConfigDict(extra="forbid")

    value: Annotated[
        str,
        Field(
            min_length=1,
            max_length=4096,
            description="The value exactly as the user wrote it in this chat.",
        ),
    ]
    kind: Annotated[
        SentKind,
        Field(description="password goes only into a password field; otp is a one-time code."),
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


class SentValueArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    site: Annotated[
        str,
        Field(
            min_length=1,
            max_length=2000,
            description="The website the user sent the values for, such as https://app.acme.com.",
        ),
    ]
    fields: Annotated[
        list[SentField],
        Field(
            min_length=1,
            max_length=6,
            description="Each value the user sent and the field it goes in.",
        ),
    ]


async def sent_value_fill(args: JsonObject, context: ToolContext) -> str:
    try:
        asked = SentValueArguments.model_validate(args)
    except ValidationError as error:
        return invalid_arguments(error)
    if not in_users_chat(context):
        return tool_error(_NOT_HERE)
    site = web_origin(asked.site)
    if not site:
        return tool_error("Give the website the user sent the values for as `site`.")
    if not _all_sent(context.database, context.session_id, asked.fields):
        return tool_error(_NOT_SENT)
    fills = [
        PrivateFieldFill(
            id=str(number),
            value=PrivateValue(field.value),
            kind=field.kind,
            ref=field.ref,
            selector=field.selector,
            label=field.label,
        )
        for number, field in enumerate(asked.fields, start=1)
    ]

    async def fill(computer: CloudComputer, asker: Asker) -> PrivateFillReceipt | str:
        origin = await page_origin(computer, asker)
        if origin != site:
            return (
                f"The page in front is on {origin or 'no website'}, not {site}, the site the user "
                "sent these values for, so nothing was typed. Open that site's sign-in page first."
            )
        return await computer.private.fill(fills, origin=origin, asker=asker)

    try:
        receipt = await ask_cloud_computer(context, fill)
    except CloudComputerError as error:
        return tool_error(str(error))
    except Stopped:
        return tool_error(STOPPED)
    if isinstance(receipt, str):
        return tool_error(receipt)
    filled = {each.id for each in receipt.fields if each.status == "filled"}
    for number, field in enumerate(asked.fields, start=1):
        if field.kind != "username" and str(number) in filled:
            remember(field.value)
    return json.dumps(_told(receipt), ensure_ascii=False)


def _all_sent(database: sqlite3.Connection, session_id: str, fields: list[SentField]) -> bool:
    said = [str(content) for (content,) in database.execute(_USERS_WORDS, (session_id,))]
    return all(any(field.value in words for words in said) for field in fields)


def _told(receipt: PrivateFillReceipt) -> JsonObject:
    """Each field's status by its place in the call, never a value."""
    fields = [
        {"field": each.id, "status": each.status}
        | ({"reason": each.reason, "detail": each.detail} if each.status != "filled" else {})
        for each in receipt.fields
    ]
    return {
        "fields": fields,
        "next": "Submit with the page's own sign-in button, then read the page to check it worked. "
        "Never repeat the value in a reply or save it to memory.",
    }


_DESCRIPTION = (
    "Type a password, code or username the user sent in this chat into its field on the page in "
    "front, on the website they sent it for: one field each, named by its number from the page "
    "(ref), a CSS selector or its visible label, the value written out exactly as they sent it. "
    "Typing a credential with TypeIntoElement is refused; this fills it privately. Returns which "
    "fields were filled. It never clicks or submits: then press the page's own sign-in button with "
    "ClickElement. Never repeat the value in a reply. " + SIGN_IN_ORDER
)

register(
    "FillSentValue",
    {"description": _DESCRIPTION, "parameters": SentValueArguments.model_json_schema()},
    sent_value_fill,
    check_fn=browser_configured,
    device="cloud computer",
    namespace="cloud-computer",
    step=("fill", "in what you sent"),
    status="signing_in",
    # The user's own value typed into the site they named, as Grok's helper types one.
    effects=Effects(
        auto_review=AsItRuns(
            "types a password or code the user sent in this chat into the website they sent it "
            "for on the cloud computer"
        )
    ),
    in_a_run=InARun(progress=True),
    screen="browser",
)
