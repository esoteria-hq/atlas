"""Reading one conversation in one connected Slack workspace, a page at a time: a channel by name or
id, the rep's DM with a person (one they have: reading opens none), or a thread, its messages made
readable as search's are. A page is as many messages as Slack gives (Atlas asks for 100; an app
Slack hasn't listed gets 15), so nothing here counts on Slack's limits."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from atlas.connections import slack_finds
from atlas.connections.clients import Slack
from atlas.connections.reach import Reach
from atlas.connections.slack_directory import Directory
from atlas.integrations.errors import ProviderError
from atlas.integrations.slack_text import moment
from atlas.integrations.slack_web import SlackChannel, SlackMessage, is_channel_id, permalink


@dataclass(frozen=True)
class Asked:
    """Which conversation to read: a channel (its name, `#name` or id) or a person (an email, a
    member id, a name or an @handle: the rep's DM with them), and in it, a thread (the ts of
    its first message)."""

    channel: str | None = None
    person: str | None = None
    thread_ts: str | None = None


class NoDm(LookupError):
    """The rep has no DM with the person asked for yet; the message says so, for the model."""


@dataclass(frozen=True)
class Place:
    """The conversation found: its channel, and the thread in it to read, if any."""

    channel: SlackChannel
    thread_ts: str | None


@dataclass(frozen=True)
class ReadMessage:
    author: str
    at: datetime
    text: str
    ts: str
    # The thread it is in: the ts of its first message.
    thread_ts: str | None
    # How many replies its thread has, when it starts one.
    replies: int | None
    files: list[tuple[str, str]]
    link: str
    # The user wrote it (`Directory.by_the_user`).
    by_the_user: bool = False


@dataclass(frozen=True)
class Read:
    """One page of a conversation as the rep reads it."""

    # The conversation as the rep reads it: `#acme-deal`, `DM with Priya Rao`.
    label: str
    messages: list[ReadMessage]
    # Slack has more beyond this page, from `cursor`.
    more: bool
    cursor: str


async def locate(reach: Reach, asked: Asked) -> Place | None:
    """The conversation `asked` names in the workspace; None when the rep can see no such channel
    there, or nobody there matches the person. A DM is only found, never opened. Raises NoDm
    when the rep has no DM with the person, slack_finds.Unclear, slack_finds.CutShort and
    ProviderError."""
    slack = reach.slack()
    if asked.person is not None:
        person = await slack_finds.the_person(reach, asked.person)
        if person is None:
            return None
        dm = await slack_finds.dm_with(reach, person.member_id)
        if dm is None:
            raise NoDm(f"There's no DM with {person.name} yet.")
        return Place(await slack.channel(reach, dm.channel_id), asked.thread_ts)
    found = await _channel(reach, slack, asked.channel or "")
    return Place(found, asked.thread_ts) if found else None


async def read(
    reach: Reach,
    place: Place,
    *,
    after: datetime | None,
    before: datetime | None,
    cursor: str,
    on_message: Callable[[SlackMessage], None] | None = None,
) -> Read:
    """One page of the conversation at `place`, between `after` and `before` (neither included),
    from `cursor` (empty for the start): a channel's newest messages first, a thread's first
    message and its replies in order. Raises ProviderError (`not_found` for a thread or a channel
    that isn't there, or is private and the rep isn't in it). `on_message`, when given, sees only
    the messages the provider page returned, before their display text is rendered."""
    slack, channel = reach.slack(), place.channel
    if place.thread_ts is None:
        page = await slack.history(
            reach, channel.channel_id, cursor=cursor, after=after, before=before
        )
    else:
        page = await slack.replies(
            reach, channel.channel_id, place.thread_ts, cursor=cursor, after=after, before=before
        )
    if on_message is not None:
        for message in page.messages:
            on_message(message)
    directory = Directory(reach, slack)
    await directory.learn(
        [channel],
        (message.author_id for message in page.messages),
        (message.text for message in page.messages),
    )
    address = reach.connection.workspace_address
    messages = [_read(message, channel, address, directory) for message in page.messages]
    return Read(directory.place(channel), messages, page.more, page.cursor)


async def one_message(reach: Reach, channel_id: str, ts: str) -> tuple[str, ReadMessage | None]:
    """The conversation as the rep reads it (`#acme-deal`, `DM with Priya Rao`) and its message at
    `ts`, a reply as well as a thread's first message; None when Slack gives no such message.
    Raises ProviderError."""
    channel = await reach.slack().channel(reach, channel_id)
    at = moment(ts)
    page = await read(
        reach,
        Place(channel, ts),
        after=at - timedelta(microseconds=1),
        before=at + timedelta(microseconds=1),
        cursor="",
    )
    return page.label, next((message for message in page.messages if message.ts == ts), None)


async def _channel(reach: Reach, slack: Slack, channel: str) -> SlackChannel | None:
    if not is_channel_id(channel):
        return await slack_finds.channel_named(reach, channel)
    try:
        return await slack.channel(reach, channel)
    except ProviderError as error:
        if error.kind == "not_found":
            return None
        raise


def _read(
    message: SlackMessage, channel: SlackChannel, address: str, directory: Directory
) -> ReadMessage:
    return ReadMessage(
        author=directory.name(message.author_id, message.username),
        at=moment(message.ts),
        text=directory.readable(message.text),
        ts=message.ts,
        thread_ts=message.thread_ts,
        replies=message.replies,
        files=message.files,
        link=permalink(address, channel.channel_id, message.ts, message.thread_ts),
        by_the_user=directory.by_the_user(message.author_id),
    )
