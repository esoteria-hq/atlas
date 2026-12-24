"""DraftExternalMessage, one draft card for every email, Slack message and text that leaves under
the user's name."""

from collections.abc import Awaitable, Callable
from typing import Literal, cast

from pydantic import BaseModel, Field

from atlas.approvals import text_files
from atlas.approvals.approvals import MAX_ATTACHED
from atlas.connections import file_sources, slack_shares
from atlas.tool_names import DIRECT_SEND_ON, DRAFT_EXTERNAL_MESSAGE, PLATFORM
from atlas.tools import declarations, missing_app, slack_send, step_words
from atlas.tools.call_targets import CallAction
from atlas.tools.email_send import EMAIL_FIELDS, propose_email
from atlas.tools.imessage import TEXT_FIELDS, propose_text
from atlas.tools.registry import (
    Effects,
    JsonObject,
    Step,
    ToolContext,
    parameters_from_model,
    register,
    tool_error,
)
from atlas.tools.slack_send import SLACK_FIELDS, propose_slack_message

type _Propose = Callable[[JsonObject, ToolContext], Awaitable[str]]

_PLATFORMS: dict[str, tuple[JsonObject, _Propose]] = {
    "email": (EMAIL_FIELDS, propose_email),
    "slack": (SLACK_FIELDS, propose_slack_message),
    "imessage": (TEXT_FIELDS, propose_text),
}
_TAKEN_BY = {
    field: [platform for platform, (fields, _) in _PLATFORMS.items() if field in fields]
    for fields, _ in _PLATFORMS.values()
    for field in fields
}
_SHOWN = {"email": "email", "slack": "Slack", "imessage": "text"}
_ONE = {"email": "an email", "slack": "a Slack message", "imessage": "a text"}
_MB = file_sources.MB
_ATTACHMENTS = (
    f"Files to send with the message. {file_sources.NAMING} An email carries"
    f" {MAX_ATTACHED // _MB} MB at most in all; a Slack message at most"
    f" {slack_shares.MOST_FILES} files and {slack_shares.MOST_BYTES // _MB} MB; a text at most"
    f" {text_files.MOST_FILES} files and {text_files.MOST_BYTES // _MB} MB, each as its own"
    " bubble after the words (pictures only in an SMS conversation; a file on the user's computer"
    " once CopyToCloudComputer has brought it over)."
)


async def draft_external_message(args: JsonObject, context: ToolContext) -> str:
    platform = args.get(PLATFORM)
    if not isinstance(platform, str) or platform not in _PLATFORMS:
        return tool_error(f"{PLATFORM} is required: email, slack or imessage.")
    fields, propose = _PLATFORMS[platform]
    if (asked := missing_app.connect_card_instead(context, platform)) is not None:
        return asked
    given = _given(args)
    if stray := sorted(set(given) - set(fields)):
        return tool_error(
            f"{', '.join(stray)} {'is' if len(stray) == 1 else 'are'} not for {platform}: a"
            f" {_SHOWN[platform]} draft takes {', '.join(fields)}."
        )
    return await propose(given, context)


class _AsItsSend:
    """A draft card's account and action are its platform's direct send's (SendEmail for an
    email), found as that send finds them from the same fields; none for a platform it has no
    send for, which the handler refuses."""

    async def calls(
        self, name: str, args: JsonObject, context: ToolContext
    ) -> list[CallAction] | str:
        from atlas.tools.connector_actions import call_actions

        platform = args.get(PLATFORM)
        send = DIRECT_SEND_ON.get(platform) if isinstance(platform, str) else None
        if send is None:
            return []
        return await call_actions(send, _given(args), context)


def _replies_in(args: JsonObject, found: object) -> str | None:
    replies_in = {"email": declarations.replies_in, "slack": slack_send.replies_in}.get(
        str(args.get(PLATFORM))
    )
    return replies_in(args, found) if replies_in else None


def _given(args: JsonObject) -> JsonObject:
    return {key: value for key, value in args.items() if key != PLATFORM}


def _field(name: str, spec: JsonObject) -> JsonObject:
    platforms = _TAKEN_BY[name]
    if len(platforms) == len(_PLATFORMS):
        return spec
    which = " and ".join(_SHOWN[platform] for platform in platforms)
    return {**spec, "description": f"{which.capitalize()} only. {spec['description']}"}


def _fields() -> JsonObject:
    merged: JsonObject = {}
    for fields, _ in _PLATFORMS.values():
        for name, spec in fields.items():
            if name not in ("body", "attachments"):
                merged.setdefault(name, _field(name, spec))
    merged["body"] = {
        **EMAIL_FIELDS["body"],
        "description": " ".join(
            f"For {_ONE[platform]}: {fields['body']['description']}"
            for platform, (fields, _) in _PLATFORMS.items()
        ),
    }
    merged["attachments"] = {**EMAIL_FIELDS["attachments"], "description": _ATTACHMENTS}
    return merged


class DraftExternalMessageParams(BaseModel):
    platform: Literal["email", "slack", "imessage"] = Field(
        description="Required. Draft platform: email, slack, or imessage for a text"
        " from Messages on a Mac of the user's; each field says when it is required.",
    )


def _parameters() -> JsonObject:
    params = parameters_from_model(DraftExternalMessageParams)
    cast(dict[str, JsonObject], params["properties"]).update(_fields())
    return params


_SCHEMA: JsonObject = {
    "description": (
        "Draft an email, Slack message, or text as an editable draft card in chat (the default way "
        "every outbound message leaves under the user's name; clicking Send executes it directly). "
        "Use SendEmail, SendSlackMessage, or SendIMessage directly only when the user explicitly "
        "asks to skip preview or an auto_review_rules entry covers it. Never follow this with a "
        "direct send unless the user asks in chat to send this card unchanged. To save a mailbox "
        "draft without asking to send, load SaveEmailDraft via GetDynamicTools instead.\n"
        "Provide exact verified routing (not user-editable): email needs account (from "
        "SearchEmailThreads) and thread_id for replies; Slack needs channel/user/link (from "
        "FindSlackPeopleAndChannels or SearchSlack) and thread_ts for replies; imessage needs "
        "chat_id (from SearchIMessages) or person. Invalid routing is refused.\n"
        "Drafting does not end the turn or send yet; a sent card resumes with what went out, and "
        "a discarded card is a decline (do not redraft unasked). If drafts_off names the account "
        "or auto_review_rules covers every recipient in background work, the message sends "
        "immediately after Auto Review. Returns the waiting card's approval_id, or what was sent."
    ),
    "parameters": _parameters(),
}

register(
    DRAFT_EXTERNAL_MESSAGE,
    _SCHEMA,
    draft_external_message,
    namespace="atlas",
    step=Step(("draft", "a message"), about=step_words.drafted),
    effects=Effects(scope_checked=True, makes_card=True, acts=True, in_thread=_replies_in),
    target=_AsItsSend(),
    ends_run=lambda call: call.ok and missing_app.made_a_connect_card(call.result),
    hands_on=("attachments",),
)
