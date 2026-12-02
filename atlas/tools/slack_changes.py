"""`EditSlackMessage`, `DeleteSlackMessage`, `ReactToSlackMessage` and `SetSlackStatus`: Grok Bot's
EditOwnSlackMessage, DeleteOwnSlackMessage, ReactToSlackMessage and SetSlackStatus, as the user, in
the workspace the message is in. Each is a write the user reviews on a `tool.action` card
(`Effects.review`); `pinned` fixes its workspace, conversation and message before the card is made,
so the card shows, and its yes runs, exactly that. An edit, a reaction or a status reaches people
with no draft step and goes once Auto Review lets it (`action_decision.sends`); taking back a
message always keeps its card (the floor, `floor.clear_of_floor`). Edit and delete reach only a
message Atlas sent (`store.approvals.slack_sent`), never one the user typed
(docs/adr/2026-11-02-taking-back-a-slack-message-keeps-its-card.md)."""

import json
import re
from collections.abc import Awaitable
from datetime import UTC, timedelta

from atlas.config import rep_timezone
from atlas.connections.reach import NO_SLACK, NotConnected, Reach
from atlas.connections.slack_conversations import Asked, one_message
from atlas.connections.slack_files import in_workspace
from atlas.connections.slack_finds import CutShort, Unclear
from atlas.integrations.errors import ProviderError, may_have_done
from atlas.integrations.slack_web import message_link
from atlas.store.approvals import slack_sent
from atlas.time_zones import time_of_day
from atlas.tools.action_cards import AppCards, Line
from atlas.tools.arguments import text
from atlas.tools.call_targets import Found, Target
from atlas.tools.connected import acting, reachable_from, selected_connection
from atlas.tools.registry import (
    Account,
    Declaration,
    Effects,
    JsonObject,
    ToolContext,
    register,
    tool_error,
    tools_where,
)
from atlas.tools.slack_results import Refused, answer_or_why, located, why_not

# The writes that change a message Atlas sent.
_OWN_MESSAGE = frozenset({"EditSlackMessage", "DeleteSlackMessage"})
# Slack's longest status (`users.profile.set`), and the longest it is set for here: a week.
_STATUS_CHARS = 100
_MOST_MINUTES = 7 * 24 * 60
# An emoji's name as Slack takes it: letters, digits, `_`, `-`, `+`, with or without colons.
_EMOJI = re.compile(r":?([a-z0-9_+-]+):?")
# The most of a message its card quotes.
_QUOTE_CHARS = 80
_NOT_ATLAS = (
    "Atlas didn't send that message, so it won't change or delete it: Atlas only edits or takes"
    " back messages it posted itself. The user can change their own messages in Slack."
)


def _a_slack_change(tool: Declaration) -> bool:
    return tool.namespace == "slack" and tool.effects.review == "card"


def slack_changes() -> frozenset[str]:
    """The writes this module makes: the tools in Slack's namespace the user reviews on a card."""
    return tools_where(_a_slack_change)


async def pinned(
    name: str, args: JsonObject, context: ToolContext
) -> tuple[JsonObject, str, dict[str, str]] | str:
    """The call's arguments with its workspace (`connection`), and for a message its `channel` and
    `ts`, fixed as its card shows them; the workspace's name for the card; and the names its card
    says for those ids (`_names`). Or why not in words for the model, before any card: arguments
    it can't run with, or an edit or delete of a message Atlas didn't send."""
    if why := _why_not(name, args):
        return tool_error(why)
    if name == "SetSlackStatus":
        status = await answer_or_why(STATUS.of(args, context), Refused, NotConnected)
        if isinstance(status, str):
            return tool_error(status)
        if status is None:
            return tool_error(NO_SLACK)
        found = status.reach
        return {**args, "connection": found.connection.id}, found.connection.workspace_name, {}
    place = await answer_or_why(MESSAGE.of(args, context), Refused, NotConnected, Unclear, CutShort)
    if isinstance(place, str):
        return tool_error(place)
    if place is None:
        return tool_error(NO_SLACK)
    reach, (channel_id, ts) = place.reach, place.data
    if name in _OWN_MESSAGE and not slack_sent(
        context.database, reach.connection.id, channel_id, ts
    ):
        return tool_error(_NOT_ATLAS)
    pinned_args = {**args, "connection": reach.connection.id, "channel": channel_id, "ts": ts}
    return pinned_args, reach.connection.workspace_name, await _names(reach, channel_id, ts)


async def _names(reach: Reach, channel_id: str, ts: str) -> dict[str, str]:
    """What the card says for the conversation's id and the message's ts: `#deals`, and the
    message as a quote with its author and time in the user's zone; an id Slack can't name is
    left as it is."""
    try:
        label, found = await one_message(reach, channel_id, ts)
    except ProviderError:
        return {}
    names = {channel_id: label}
    if found is not None:
        words = " ".join(found.text.split())
        quote = words if len(words) <= _QUOTE_CHARS else words[: _QUOTE_CHARS - 1].rstrip() + "…"
        at = found.at.astimezone(rep_timezone() or UTC)
        names[ts] = f"“{quote}” {found.author}, {at:%b} {at.day}, {time_of_day(at)}"
    return names


async def _found_message(args: JsonObject, context: ToolContext) -> Found[tuple[str, str]] | None:
    """The workspace a message is in, with its conversation id and ts (`_message`), among the
    user's workspaces; None when none is connected."""
    reaches = acting(context, reachable_from(context, "slack"))
    if not reaches:
        return None
    reach, channel_id, ts = await _message(args, reaches)
    return Found([reach], (channel_id, ts))


async def _found_workspace(args: JsonObject, context: ToolContext) -> Found[None] | None:
    """The workspace named, or the only one (`_workspace`); None when none is connected."""
    reaches = acting(context, reachable_from(context, "slack"))
    if not reaches:
        return None
    return Found([await _workspace(args, reaches)], None)


def _why(error: Exception) -> str | None:
    return why_not(error, Refused, NotConnected, Unclear, CutShort)


# The message a change acts on, found once: by its link, or by its channel in the one workspace
# that has it. Its account's level applies there, and its card pins it (`pinned`).
MESSAGE = Target(_found_message, _why)
# The workspace a status is set in: the one named, or the only one.
STATUS = Target(_found_workspace, _why)


def _why_not(name: str, args: JsonObject) -> str | None:
    """Why the call can't run as given, whoever says yes to it; None when it can."""
    if name == "EditSlackMessage" and text(args, "text") is None:
        return "text is required: the message's new words, in Slack's markup."
    if name == "ReactToSlackMessage" and _emoji(args) is None:
        return "emoji is required: its Slack name, such as eyes or :white_check_mark:."
    if name != "SetSlackStatus" or args.get("clear") is True:
        return None
    words = (text(args, "text") or "").strip()
    if not words and not (text(args, "emoji") or "").strip():
        return "Give text, emoji or both for the status, or clear: true to clear it."
    if len(words) > _STATUS_CHARS:
        return f"A Slack status is at most {_STATUS_CHARS} characters."
    minutes = args.get("minutes")
    if minutes is not None and (not isinstance(minutes, int) or not 0 < minutes <= _MOST_MINUTES):
        return f"minutes is a whole number from 1 to {_MOST_MINUTES} (a week)."
    return None


def _emoji(args: JsonObject) -> str | None:
    """The emoji's name, without colons, as Slack takes it; None when there is none."""
    found = _EMOJI.fullmatch((text(args, "emoji") or "").strip().lower())
    return found[1] if found else None


async def _workspace(args: JsonObject, reaches: list[Reach]) -> Reach:
    """The workspace named, or the only one connected. Raises Refused and NotConnected."""
    there = in_workspace(reaches, text(args, "workspace"))
    if len(there) > 1:
        names = ", ".join(reach.connection.workspace_name for reach in there)
        raise Refused(f"Say which workspace with workspace: {names}.")
    return there[0]


async def _message(args: JsonObject, reaches: list[Reach]) -> tuple[Reach, str, str]:
    """The workspace, conversation id and ts of the message the call names: by its link, or by
    channel and ts. Raises Refused, NotConnected, Unclear, CutShort and ProviderError."""
    link = text(args, "link")
    if link is not None:
        found = message_link(link)
        if found is None:
            raise Refused(
                "That isn't a Slack message link; one looks like"
                " https://acme.slack.com/archives/C0123ABCD/p1760000000000200."
            )
        there = [r for r in reaches if r.connection.workspace_address == found.address]
        if not there:
            raise Refused(f"{found.address} isn't a connected Slack workspace.")
        return there[0], found.channel_id, found.ts
    channel, ts = text(args, "channel"), text(args, "ts")
    if channel is None or ts is None:
        raise Refused("Say which message: link (its Slack link), or channel and ts.")
    reach, place = await located(in_workspace(reaches, text(args, "workspace")), Asked(channel))
    return reach, place.channel.channel_id, ts


def _ready(name: str, args: JsonObject, context: ToolContext) -> Reach | str:
    """The workspace the card fixed, as the card runs, checked again: arguments it can run with,
    the workspace still connected, and for an edit or delete a message Atlas sent; or why not."""
    if why := _why_not(name, args):
        return tool_error(why)
    try:
        reach = selected_connection(context, "slack", text(args, "connection"))
    except NotConnected as error:
        return tool_error(str(error))
    channel, ts = str(args.get("channel")), str(args.get("ts"))
    if name in _OWN_MESSAGE and not slack_sent(context.database, reach.connection.id, channel, ts):
        return tool_error(_NOT_ATLAS)
    return reach


def _refused(error: ProviderError) -> str:
    """Slack's refusal for the model, marked uncertain when Slack may have done it anyway."""
    return tool_error(str(error), **({"uncertain": True} if may_have_done(error) else {}))


async def _done(change: Awaitable[None], words: str) -> str:
    """The change's answer for the model: `words` once Slack took it, or why not."""
    try:
        await change
    except ProviderError as error:
        return _refused(error)
    return json.dumps({"message": words}, ensure_ascii=False)


async def slack_edit(args: JsonObject, context: ToolContext) -> str:
    reach = _ready("EditSlackMessage", args, context)
    if isinstance(reach, str):
        return reach
    change = reach.slack().update(reach, str(args["channel"]), str(args["ts"]), str(args["text"]))
    return await _done(change, "Edited the message. Slack shows it as edited.")


async def slack_delete(args: JsonObject, context: ToolContext) -> str:
    reach = _ready("DeleteSlackMessage", args, context)
    if isinstance(reach, str):
        return reach
    try:
        await reach.slack().delete(reach, str(args["channel"]), str(args["ts"]))
    except ProviderError as error:
        # The message not there any more: already taken back, as asked. Any other "not found"
        # (the channel, say, once the user left it) leaves it where everyone still sees it.
        if error.said != "message_not_found":
            return _refused(error)
    return json.dumps({"message": "The message is gone from Slack."})


async def slack_react(args: JsonObject, context: ToolContext) -> str:
    reach = _ready("ReactToSlackMessage", args, context)
    if isinstance(reach, str):
        return reach
    emoji, remove = str(_emoji(args)), args.get("remove") is True
    try:
        await reach.slack().react(
            reach, str(args["channel"]), str(args["ts"]), emoji, remove=remove
        )
    except ProviderError as error:
        # Already there, or already gone: the message is as asked.
        if error.said not in ("already_reacted", "no_reaction"):
            return _refused(error)
    said = f"Took :{emoji}: off the message." if remove else f"Reacted with :{emoji}:."
    return json.dumps({"message": said})


async def slack_status(args: JsonObject, context: ToolContext) -> str:
    reach = _ready("SetSlackStatus", args, context)
    if isinstance(reach, str):
        return reach
    if args.get("clear") is True:
        change = reach.slack().set_status(reach, "", "", expiration=0)
        return await _done(change, "Cleared the user's Slack status.")
    words = (text(args, "text") or "").strip()
    emoji = (text(args, "emoji") or "").strip().strip(":")
    minutes = args.get("minutes")
    until = int((context.clock() + timedelta(minutes=minutes)).timestamp()) if minutes else 0
    change = reach.slack().set_status(reach, words, f":{emoji}:" if emoji else "", expiration=until)
    return await _done(change, "Set the user's Slack status.")


_SLACK = AppCards("Slack", ("connection", "workspace", "link"))
# A message's card lines: its conversation and the message, each read as its name (`_names`).
_MESSAGE = (Line("Conversation", "channel"), Line("Message", "ts"))
_WHERE = {
    "link": {"type": "string", "description": "The message's Slack link."},
    "channel": {
        "type": "string",
        "description": "Instead of link: the conversation's name or id; give ts too.",
    },
    "ts": {"type": "string", "description": "With channel: the message's ts."},
    "workspace": {
        "type": "string",
        "description": "The workspace, by name or Slack address, when channel is used.",
    },
}

register(
    "EditSlackMessage",
    {
        "description": (
            "Change the words of a Slack message Atlas sent for the user (one an approved Slack "
            "card posted), to fix a mistake or update it. Never a message the user typed or anyone "
            "else's: those are refused. Name it by link (the link its card gave), or channel and "
            "ts. text is the whole new message in Slack's markup. Slack shows it as edited and "
            "notifies nobody again. It goes once Auto Review lets it; one adding @channel, @here "
            "or a link to a private file waits on its card. Returns an action receipt. Not for "
            "posting a new message."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                **_WHERE,
                "text": {"type": "string", "description": "The message's new words."},
            },
            "required": ["text"],
        },
    },
    slack_edit,
    needs=Account("slack"),
    card=_SLACK.card("Edit your Slack message", "Edit", *_MESSAGE, Line("New words", "text")),
    namespace="slack",
    step=("edit", "a Slack message"),
    effects=Effects(
        scope_checked=True,
        review="card",
        tells_people=True,
        auto_review="when its card runs",
        acts=True,
    ),
    row=("Edit messages Atlas sent", "sends"),
    target=MESSAGE,
)
register(
    "DeleteSlackMessage",
    {
        "description": (
            "Take back a Slack message Atlas sent for the user (one an approved Slack card "
            "posted): it is deleted for everyone and can't be restored. Never a message the user "
            "typed or anyone else's: those are refused. Name it by link or channel and ts. It "
            "always waits on its card for the user's yes. Returns its approval card. Not for "
            "editing a message."
        ),
        "parameters": {"type": "object", "properties": _WHERE},
    },
    slack_delete,
    needs=Account("slack"),
    card=_SLACK.card("Delete your Slack message", "Delete", *_MESSAGE),
    namespace="slack",
    step=("take", "back a Slack message"),
    # On the floor, so it runs only on the user's yes, when Auto Review checks it.
    effects=Effects(
        scope_checked=True,
        review="card",
        deletes_for_good=True,
        auto_review="when its card runs",
        acts=True,
    ),
    row=("Delete messages Atlas sent", "changes"),
    target=MESSAGE,
)
register(
    "ReactToSlackMessage",
    {
        "description": (
            "React to a Slack message as the user with an emoji, or take the user's reaction off "
            "(remove: true): to acknowledge a message (eyes), mark it done (white_check_mark) or "
            "agree. Any message the user can see. Name it by link or channel and ts. It goes once "
            "Auto Review lets it. Returns an action receipt. Not for replying with text."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                **_WHERE,
                "emoji": {
                    "type": "string",
                    "description": "The emoji's Slack name, such as eyes or :white_check_mark:.",
                },
                "remove": {"type": "boolean", "description": "Take the reaction off instead."},
            },
            "required": ["emoji"],
        },
    },
    slack_react,
    needs=Account("slack"),
    card=_SLACK.card("React in Slack", "React", *_MESSAGE, Line("Emoji", "emoji")),
    namespace="slack",
    step=("react", "to a Slack message"),
    effects=Effects(
        scope_checked=True,
        review="card",
        tells_people=True,
        auto_review="when its card runs",
        acts=True,
    ),
    row=("React to messages", "sends"),
    target=MESSAGE,
)
register(
    "SetSlackStatus",
    {
        "description": (
            "Set the user's Slack status (text, emoji, for minutes) or clear it (clear: true), "
            "only when they ask. Everyone in the workspace sees it. It goes once Auto Review lets "
            "it. Returns an action receipt. Not for setting a status on someone else's account."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "The status, at most 100 characters."},
                "emoji": {"type": "string", "description": "Its emoji, such as :palm_tree:."},
                "minutes": {
                    "type": "integer",
                    "description": "How long it lasts, up to a week; leave out for no end.",
                },
                "clear": {"type": "boolean", "description": "Clear the status instead."},
                "workspace": {
                    "type": "string",
                    "description": "The workspace, when more than one is connected.",
                },
            },
        },
    },
    slack_status,
    needs=Account("slack"),
    card=_SLACK.card(
        "Set your Slack status", "Set", Line("Status", "text"), Line("Emoji", "emoji")
    ),
    namespace="slack",
    step=("update", "your Slack status"),
    effects=Effects(
        scope_checked=True,
        review="card",
        tells_people=True,
        auto_review="when its card runs",
        acts=True,
    ),
    row=("Set your status", "changes"),
    target=STATUS,
)
