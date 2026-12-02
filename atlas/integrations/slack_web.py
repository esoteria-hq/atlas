"""The Slack Web API methods chat reads with, as the rep: search, people, channels, the rep's DMs
and group DMs (listed, never opened) and one conversation's messages, their answers read into plain
types; and Slack's message links, read and made. Each method goes through `slack.call`, so Slack's
refusals arrive as ProviderError."""

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from atlas.integrations.json_shapes import json_list, json_object
from atlas.integrations.slack import call

type ChannelKind = Literal["channel", "im", "mpim"]

# How many people or channels Atlas asks Slack for at a time (Slack's suggested most).
PAGE = 200
# How many messages Atlas asks for a page of a conversation: Slack's suggested most. Slack may give
# fewer (15 to an app it hasn't listed), so nothing counts on getting this many.
_MESSAGES = 100
# A member id (U…, or W… in an Enterprise Grid org) and a conversation's id (C…, G…, D…). Slack's
# handles and channel names are lowercase, so neither is ever mistaken for one.
_MEMBER_ID = re.compile(r"[UW][A-Z0-9]{2,}")
_CHANNEL_ID = re.compile(r"[CGD][A-Z0-9]{2,}")


@dataclass(frozen=True)
class SlackPerson:
    member_id: str
    # Their real name, else their display name, else their handle.
    name: str
    display_name: str
    handle: str
    title: str
    email: str
    timezone: str
    deleted: bool
    bot: bool
    # The id of the workspace they belong to: another company's for someone the rep reaches
    # through a shared channel; empty when Slack didn't say.
    team: str = ""


@dataclass(frozen=True)
class SlackChannel:
    """A channel, a DM (`im`, named by the other person's member id) or a group DM (`mpim`)."""

    channel_id: str
    name: str
    kind: ChannelKind
    private: bool
    # Shared with another company (Slack's `is_ext_shared`; `is_shared` also counts sharing
    # inside one Enterprise Grid org).
    shared: bool
    # How many people are in it, when Slack said.
    members: int | None = None
    archived: bool = False
    # Whether the rep is in it (Slack's `is_member`); None when Slack didn't say, as for a DM.
    member: bool | None = None


@dataclass(frozen=True)
class SlackMatch:
    """One message search found."""

    channel: SlackChannel
    # The author's member id; empty for a bot or an app.
    author_id: str
    username: str
    ts: str
    text: str
    link: str
    # The thread the message is in: the ts of its first message.
    thread_ts: str | None
    # Each file posted with it, as (id, name).
    files: list[tuple[str, str]]


@dataclass(frozen=True)
class SlackMessage:
    """One message of a conversation, as its history or a thread gives it."""

    # The author's member id; empty for a bot or an app, which `username` may name.
    author_id: str
    username: str
    ts: str
    text: str
    # The thread it is in: the ts of its first message.
    thread_ts: str | None
    # How many replies its thread has, when it starts one.
    replies: int | None
    # Each file posted with it, as (id, name).
    files: list[tuple[str, str]]


@dataclass(frozen=True)
class MessagePage:
    """One page of a conversation, as many messages as Slack gave."""

    messages: list[SlackMessage]
    # Slack has more beyond this page.
    more: bool
    # Where the next page starts; empty when there is none.
    cursor: str


@dataclass(frozen=True)
class MessageLink:
    """What a message's link points at: the workspace's address (acme.slack.com), the
    conversation, the message, and the thread it replies in."""

    address: str
    channel_id: str
    ts: str
    thread_ts: str | None


@dataclass(frozen=True)
class SearchPage:
    matches: list[SlackMatch]
    # How many messages match in all, of which `matches` are the newest.
    total: int


def is_member_id(text: str) -> bool:
    return _MEMBER_ID.fullmatch(text) is not None


def is_channel_id(text: str) -> bool:
    return _CHANNEL_ID.fullmatch(text) is not None


def message_link(link: str) -> MessageLink | None:
    """What a Slack message link points at
    (`https://acme.slack.com/archives/C123/p1760000000000200`, with `?thread_ts=…` for a reply);
    None for anything else."""
    parts = urlsplit(link.strip())
    path = re.fullmatch(r"/archives/([CGD][A-Z0-9]{2,})/p(\d{7,})/?", parts.path)
    if parts.scheme != "https" or not (parts.hostname or "").endswith(".slack.com") or not path:
        return None
    digits = path.group(2)
    thread_ts = parse_qs(parts.query).get("thread_ts", [None])[0]
    return MessageLink(
        parts.hostname or "", path.group(1), f"{digits[:-6]}.{digits[-6:]}", thread_ts
    )


def permalink(address: str, channel_id: str, ts: str, thread_ts: str | None) -> str:
    """The link to a message in the workspace at `address`, made as Slack makes them, so it costs
    no call; a reply's names its thread."""
    link = f"https://{address}/archives/{channel_id}/p{ts.replace('.', '')}"
    if thread_ts and thread_ts != ts:
        link += f"?{urlencode({'thread_ts': thread_ts, 'cid': channel_id})}"
    return link


async def search(http: httpx.AsyncClient, token: str, query: str, *, count: int) -> SearchPage:
    """The newest `count` messages (at most 100) Slack's search finds for `query`, which may hold
    Slack's modifiers (`from:`, `in:`, `after:`, `before:`), in everything the rep can see."""
    answer = await call(
        http,
        token,
        "search.messages",
        query=query,
        count=str(count),
        sort="timestamp",
        sort_dir="desc",
    )
    found = json_object(answer.get("messages"))
    matches = [_match(json_object(match)) for match in json_list(found.get("matches"))]
    total = found.get("total")
    return SearchPage(matches, total if isinstance(total, int) else len(matches))


async def person(http: httpx.AsyncClient, token: str, member_id: str) -> SlackPerson:
    """Who `member_id` is. Raises ProviderError (`not_found` for nobody)."""
    answer = await call(http, token, "users.info", user=member_id)
    return _person(json_object(answer.get("user")))


async def person_by_email(http: httpx.AsyncClient, token: str, email: str) -> SlackPerson:
    """Who has `email` in the workspace. Raises ProviderError (`not_found` for nobody)."""
    answer = await call(http, token, "users.lookupByEmail", email=email)
    return _person(json_object(answer.get("user")))


async def channel(http: httpx.AsyncClient, token: str, channel_id: str) -> SlackChannel:
    """The channel, with how many people are in it. Raises ProviderError (`not_found` for one
    that isn't there or the rep can't see)."""
    answer = await call(
        http, token, "conversations.info", channel=channel_id, include_num_members="true"
    )
    return _channel(json_object(answer.get("channel")))


async def people(
    http: httpx.AsyncClient, token: str, *, cursor: str
) -> tuple[list[SlackPerson], str]:
    """One page of everyone in the workspace from `cursor` (empty for the first), and the cursor
    of the next page (empty after the last)."""
    paging = {"cursor": cursor} if cursor else {}
    answer = await call(http, token, "users.list", limit=str(PAGE), **paging)
    found = [_person(json_object(user)) for user in json_list(answer.get("members"))]
    return found, _next(answer)


async def channels(
    http: httpx.AsyncClient, token: str, *, cursor: str, archived: bool = False
) -> tuple[list[SlackChannel], str]:
    """One page of the workspace's channels the rep can see, public and private, archived ones
    only when `archived`, from `cursor` (empty for the first), and the cursor of the next page
    (empty after the last)."""
    paging = {"cursor": cursor} if cursor else {}
    answer = await call(
        http,
        token,
        "conversations.list",
        types="public_channel,private_channel",
        exclude_archived="false" if archived else "true",
        limit=str(PAGE),
        **paging,
    )
    found = [_channel(json_object(channel)) for channel in json_list(answer.get("channels"))]
    return found, _next(answer)


async def direct_messages(
    http: httpx.AsyncClient, token: str, *, cursor: str, group: bool
) -> tuple[list[SlackChannel], str]:
    """One page of the rep's DMs (each named by the other person's member id), or with `group`
    their group DMs, from `cursor` (empty for the first), and the cursor of the next page (empty
    after the last). Only those the rep has: listing opens none."""
    paging = {"cursor": cursor} if cursor else {}
    answer = await call(
        http,
        token,
        "conversations.list",
        types="mpim" if group else "im",
        limit=str(PAGE),
        **paging,
    )
    found = [_channel(json_object(channel)) for channel in json_list(answer.get("channels"))]
    return found, _next(answer)


async def history(
    http: httpx.AsyncClient,
    token: str,
    channel_id: str,
    *,
    cursor: str,
    after: datetime | None,
    before: datetime | None,
) -> MessagePage:
    """One page of a conversation's messages, newest first, between `after` and `before` (neither
    included), from `cursor` (empty for the newest); a thread's replies aren't in it."""
    answer = await call(
        http,
        token,
        "conversations.history",
        channel=channel_id,
        limit=str(_MESSAGES),
        **_paging(cursor, after, before),
    )
    return _messages(answer)


async def replies(
    http: httpx.AsyncClient,
    token: str,
    channel_id: str,
    thread_ts: str,
    *,
    cursor: str,
    after: datetime | None,
    before: datetime | None,
) -> MessagePage:
    """One page of a thread, its first message then its replies in order, between `after` and
    `before` (neither included), from `cursor` (empty for the start). Raises ProviderError
    (`not_found` for a thread that isn't there)."""
    answer = await call(
        http,
        token,
        "conversations.replies",
        channel=channel_id,
        ts=thread_ts,
        limit=str(_MESSAGES),
        **_paging(cursor, after, before),
    )
    return _messages(answer)


async def thread_start(
    http: httpx.AsyncClient, token: str, channel_id: str, thread_ts: str
) -> SlackMessage | None:
    """The first message of the thread at `thread_ts` (a reply's ts names its thread too); None
    when Slack gives none. Raises ProviderError (`not_found` for a thread that isn't there)."""
    answer = await call(
        http, token, "conversations.replies", channel=channel_id, ts=thread_ts, limit="1"
    )
    page = _messages(answer)
    return page.messages[0] if page.messages else None


async def members(http: httpx.AsyncClient, token: str, channel_id: str) -> list[str]:
    """The member ids of the people in a group DM or a small channel: Slack's first page, up to
    100 of them."""
    answer = await call(http, token, "conversations.members", channel=channel_id, limit="100")
    return [str(member) for member in json_list(answer.get("members"))]


def _next(answer: dict[str, Any]) -> str:
    return str(json_object(answer.get("response_metadata")).get("next_cursor") or "")


def _paging(cursor: str, after: datetime | None, before: datetime | None) -> dict[str, str]:
    """History's and replies' cursor and time range, as Slack takes them."""
    paging = {"cursor": cursor} if cursor else {}
    if after is not None:
        paging["oldest"] = f"{after.timestamp():.6f}"
    if before is not None:
        paging["latest"] = f"{before.timestamp():.6f}"
    if after is not None or before is not None:
        paging["inclusive"] = "false"
    return paging


def _messages(answer: dict[str, Any]) -> MessagePage:
    messages = [message(json_object(item)) for item in json_list(answer.get("messages"))]
    return MessagePage(messages, bool(answer.get("has_more")), _next(answer))


def message(message: dict[str, Any]) -> SlackMessage:
    """One provider message in the common read shape; unknown fields are ignored."""
    bot = json_object(message.get("bot_profile"))
    replies = message.get("reply_count")
    return SlackMessage(
        author_id=str(message.get("user") or ""),
        username=str(message.get("username") or bot.get("name") or ""),
        ts=str(message.get("ts") or ""),
        text=str(message.get("text") or ""),
        thread_ts=str(message.get("thread_ts") or "") or None,
        replies=replies if isinstance(replies, int) else None,
        files=_files(message),
    )


def _files(message: dict[str, Any]) -> list[tuple[str, str]]:
    files = [json_object(file) for file in json_list(message.get("files"))]
    return [(str(file.get("id", "")), str(file.get("name", ""))) for file in files]


def _match(match: dict[str, Any]) -> SlackMatch:
    link = str(match.get("permalink") or "")
    from_link = parse_qs(urlsplit(link).query).get("thread_ts", [None])[0]
    return SlackMatch(
        channel=_channel(json_object(match.get("channel"))),
        author_id=str(match.get("user") or ""),
        username=str(match.get("username") or ""),
        ts=str(match.get("ts") or ""),
        text=str(match.get("text") or ""),
        link=link,
        thread_ts=str(match.get("thread_ts") or from_link or "") or None,
        files=_files(match),
    )


def _channel(channel: dict[str, Any]) -> SlackChannel:
    kind: ChannelKind = (
        "im" if channel.get("is_im") else "mpim" if channel.get("is_mpim") else "channel"
    )
    members, member = channel.get("num_members"), channel.get("is_member")
    # A DM has no name of its own: search names it by the other person's member id, which
    # conversations.info gives as `user`.
    name = channel.get("user") if kind == "im" else None
    return SlackChannel(
        channel_id=str(channel.get("id", "")),
        name=str(name or channel.get("name", "")),
        kind=kind,
        private=bool(channel.get("is_private")),
        shared=bool(channel.get("is_ext_shared")),
        members=members if isinstance(members, int) else None,
        archived=bool(channel.get("is_archived")),
        member=member if isinstance(member, bool) else None,
    )


def _person(user: dict[str, Any]) -> SlackPerson:
    profile = json_object(user.get("profile"))
    handle = str(user.get("name") or "")
    name = profile.get("real_name") or user.get("real_name") or profile.get("display_name")
    return SlackPerson(
        member_id=str(user.get("id", "")),
        name=str(name or handle),
        display_name=str(profile.get("display_name") or ""),
        handle=handle,
        title=str(profile.get("title") or ""),
        email=str(profile.get("email") or ""),
        timezone=str(user.get("tz") or ""),
        deleted=bool(user.get("deleted")),
        bot=bool(user.get("is_bot")),
        team=str(user.get("team_id") or ""),
    )
