"""DraftExternalMessage, Grok Bot's one draft card for every email, Slack message and text that
leaves under the user's name (`.scratch/atlas-harness-v2/spec.md`, Tools; THIRD_PARTY_NOTICES.md).
`platform` picks the channel, and the call takes that channel's own fields, as its direct send
takes them (SendEmail, SendSlackMessage, SendIMessage): the card is the one those make, which
DraftExternalMessage always leaves waiting for the user's Send, unless the account has Drafts off
(`action_decision.sends`). In a chat with no app connected for the platform, the call puts up that
app's Connect card instead, or, where several offered apps fit and the user named none, names them
for the model to ask which (`missing_app`)."""

from collections.abc import Awaitable, Callable

from atlas.approvals import text_files
from atlas.approvals.approvals import MAX_ATTACHED
from atlas.connections import file_sources, slack_shares
from atlas.tool_names import DIRECT_SEND_ON, DRAFT_EXTERNAL_MESSAGE, PLATFORM
from atlas.tools import missing_app, slack_send, step_words, tool_effects
from atlas.tools.call_targets import CallAction
from atlas.tools.email_send import EMAIL_FIELDS, propose_email
from atlas.tools.imessage import TEXT_FIELDS, propose_text
from atlas.tools.registry import Effects, JsonObject, Step, ToolContext, register, tool_error
from atlas.tools.slack_send import SLACK_FIELDS, propose_slack_message

type _Propose = Callable[[JsonObject, ToolContext], Awaitable[str]]

# Each platform's fields and the card it makes, as its direct send takes and makes them.
_PLATFORMS: dict[str, tuple[JsonObject, _Propose]] = {
    "email": (EMAIL_FIELDS, propose_email),
    "slack": (SLACK_FIELDS, propose_slack_message),
    "imessage": (TEXT_FIELDS, propose_text),
}
# Which platforms take each field, for its description.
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
    " bubble after the words (pictures only in an SMS conversation; a file on the user's Mac"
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
        # The fields its send's card is proposed from (`draft_external_message`).
        return await call_actions(send, _given(args), context)


def _replies_in(args: JsonObject, found: object) -> str | None:
    """The thread the draft's reply goes in, as its platform's send names it; none for a text."""
    replies_in = {"email": tool_effects.replies_in, "slack": slack_send.replies_in}.get(
        str(args.get(PLATFORM))
    )
    return replies_in(args, found) if replies_in else None


def _given(args: JsonObject) -> JsonObject:
    return {key: value for key, value in args.items() if key != PLATFORM}


def _field(name: str, spec: JsonObject) -> JsonObject:
    """`spec` as DraftExternalMessage takes it: its description says which platforms take it."""
    platforms = _TAKEN_BY[name]
    if len(platforms) == len(_PLATFORMS):
        return spec
    which = " and ".join(_SHOWN[platform] for platform in platforms)
    return {**spec, "description": f"{which.capitalize()} only. {spec['description']}"}


def _fields() -> JsonObject:
    """Every platform's fields; body and attachments, which all take, described for each."""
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


# Grok Bot's DraftExternalMessage word for word, with Atlas's names and channels: Slack's
# connector and its routing fields became Atlas's own, a text was added, Sand became Atlas, and
# its providerIdentifier and from fields, which Atlas has no use for, were left out.
_SCHEMA: JsonObject = {
    "description": (
        "Draft an email, Slack message or text for the user to review as an editable draft card"
        " in the chat. This is how every email, Slack message and text leaves under the user's"
        ' name, including when they ask you to send it ("send X to Y", "reply to Jane and tell'
        ' her yes"): the card is where they confirm, and pressing Send is what sends. Use'
        " SendEmail, SendSlackMessage or SendIMessage directly only when the user explicitly said"
        ' not to draft or preview this message ("just send it", "don\'t show me first"), or a'
        " saved rule in the Task note's auto_review_rules covers sending it without review (see"
        " the system prompt's rules). You write the draft in the user's voice; they can edit the"
        " words on the card and then send or discard it. The send is executed by Atlas directly"
        " when they click Send, so NEVER follow this call with SendEmail, SendSlackMessage or"
        " SendIMessage for the same message unless the user tells you in chat to send this card,"
        " and then send it unchanged (see the system prompt's rules). SaveEmailDraft is not this"
        ' card: use it only to keep a draft in their mailbox ("leave it in my drafts"). You must'
        " also provide the routing the send will use, which the user cannot edit: for an email,"
        " account exactly as SearchEmailThreads labels it, plus thread_id when replying in a"
        " thread; for Slack, the channel, people or message link it goes to, resolved with"
        " FindSlackPeopleAndChannels or SearchSlack (never guessed), plus thread_ts when replying"
        " in a thread; for a text, chat_id from SearchIMessages or person. Atlas verifies the"
        " routing before the card appears (the account's real sending address; the conversation and"
        " who it notifies; the message a reply answers) and displays those verified facts on the"
        " card. It refuses the draft when verification fails. Drafting does not end your turn and"
        " nothing is sent yet. If the user sends the card (possibly after editing), you are resumed"
        " with a summary of what actually went out; if they discard it, you are told with their"
        " next message. Treat a discard as a decline and don't redraft unasked. When the Task"
        " note's drafts_off names the account, the message goes at once instead, once Auto Review"
        " lets it; so does one in work Atlas started itself whose every recipient a rule in the"
        " Task note's auto_review_rules names for sending without a draft card. Returns the"
        " waiting card's approval_id, or, when the message went at once, what was sent."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            PLATFORM: {
                "type": "string",
                "enum": list(_PLATFORMS),
                "description": "Required. Draft platform: email, slack, or imessage for a text"
                " from the user's Messages on their Mac; each field says when it is required.",
            },
            **_fields(),
        },
        "required": [PLATFORM],
    },
}

register(
    DRAFT_EXTERNAL_MESSAGE,
    _SCHEMA,
    draft_external_message,
    namespace="atlas",
    step=Step(("draft", "a message"), about=step_words.drafted),
    effects=Effects(scope_checked=True, makes_card=True, acts=True, in_thread=_replies_in),
    target=_AsItsSend(),
    # A draft through an app that isn't connected puts up its Connect card, which ends the run.
    ends_run=lambda call: call.ok and missing_app.made_a_connect_card(call.result),
    hands_on=("attachments",),
)
