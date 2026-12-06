"""The Slack Web API methods a message goes out with, as the user: opening a DM or group DM to post
in, `chat.postMessage` (in a thread when it is a reply) and `chat.getPermalink`; and what changes
after: `chat.update` and `chat.delete` of a message, `reactions.add` and `reactions.remove`, and
`users.profile.set` for the user's status. Each goes through `slack.call`, so Slack's refusals
arrive as ProviderError. Only an approved card, or a call Auto Review let go, posts, opens or
changes anything."""

import json
from collections.abc import Sequence

import httpx

from atlas.integrations.json_shapes import json_object
from atlas.integrations.slack import call


async def open_conversation(http: httpx.AsyncClient, token: str, member_ids: Sequence[str]) -> str:
    """The id of the user's DM with one member, or group DM with several (Slack takes up to 8
    besides the user): the one they have, or a new one. Called only for an approved card, since
    a new one is made in the user's Slack whether or not anything is posted in it."""
    answer = await call(http, token, "conversations.open", users=",".join(member_ids))
    return str(json_object(answer.get("channel")).get("id", ""))


async def post(
    http: httpx.AsyncClient, token: str, channel_id: str, text: str, *, thread_ts: str | None
) -> str:
    """Post `text` (Slack's markup) in the conversation as the user, as a reply in the thread at
    `thread_ts` when given: the posted message's ts. Raises ProviderError when Slack refuses it,
    httpx errors when it doesn't answer (it may have posted)."""
    threaded = {"thread_ts": thread_ts} if thread_ts else {}
    answer = await call(http, token, "chat.postMessage", channel=channel_id, text=text, **threaded)
    return str(answer.get("ts") or "")


async def posted_link(http: httpx.AsyncClient, token: str, channel_id: str, ts: str) -> str:
    """The link to the message at `ts`, as Slack makes it. Raises ProviderError."""
    answer = await call(http, token, "chat.getPermalink", channel=channel_id, message_ts=ts)
    return str(answer.get("permalink") or "")


async def update(http: httpx.AsyncClient, token: str, channel_id: str, ts: str, text: str) -> None:
    """Make the user's message at `ts` say `text` (Slack's markup). `parse` none reads the words
    as written, as chat.postMessage does; chat.update's own default would turn a plain "@channel"
    into a mention the floor never saw. Raises ProviderError."""
    await call(http, token, "chat.update", channel=channel_id, ts=ts, text=text, parse="none")


async def delete(http: httpx.AsyncClient, token: str, channel_id: str, ts: str) -> None:
    """Remove the user's message at `ts` for everyone. Raises ProviderError."""
    await call(http, token, "chat.delete", channel=channel_id, ts=ts)


async def react(
    http: httpx.AsyncClient, token: str, channel_id: str, ts: str, emoji: str, *, remove: bool
) -> None:
    """Add, or with `remove` take off, the user's `emoji` (its name, no colons) on the message at
    `ts`. Raises ProviderError (`already_reacted`, `no_reaction` among them)."""
    method = "reactions.remove" if remove else "reactions.add"
    await call(http, token, method, channel=channel_id, timestamp=ts, name=emoji)


async def set_status(
    http: httpx.AsyncClient, token: str, text: str, emoji: str, *, expiration: int
) -> None:
    """Set the user's status to `text` and `emoji` (`:palm_tree:`) until `expiration` (a Unix
    time; 0 for no end); all empty clears it. Raises ProviderError."""
    profile = {"status_text": text, "status_emoji": emoji, "status_expiration": expiration}
    await call(http, token, "users.profile.set", profile=json.dumps(profile))
