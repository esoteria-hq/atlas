"""Reading one conversation in one connected Slack workspace, a page at a time."""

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
    channel: str | None = None
    person: str | None = None
    thread_ts: str | None = None


class NoDm(LookupError): ...


@dataclass(frozen=True)
class Place:
    channel: SlackChannel
    thread_ts: str | None


@dataclass(frozen=True)
class ReadMessage:
    author: str
    at: datetime
    text: str
    ts: str
    thread_ts: str | None
    replies: int | None
    files: list[tuple[str, str]]
    link: str
    by_the_user: bool = False


@dataclass(frozen=True)
class Read:
    label: str
    messages: list[ReadMessage]
    more: bool
    cursor: str


async def locate(reach: Reach, asked: Asked) -> Place | None:
    """None when the user can see no such channel or nobody matches the person; a DM is only
    found, never opened. Raises NoDm, slack_finds.Unclear, slack_finds.CutShort and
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
    """A channel's newest messages first, a thread's first message and its replies in order.
    Raises ProviderError (`not_found` for a missing thread or channel, or a private one the user
    isn't in). `on_message` sees only the page's messages, before their text is rendered."""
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


async def one_message(
    reach: Reach, channel_id: str, ts: str, *, thread_ts: str | None = None
) -> tuple[str, ReadMessage | None]:
    """A reply as well as a thread's first message; None when Slack gives no such message.
    Raises ProviderError."""
    channel = await reach.slack().channel(reach, channel_id)
    at = moment(ts)
    page = await read(
        reach,
        Place(channel, thread_ts or ts),
        after=at - timedelta(microseconds=1),
        before=at + timedelta(microseconds=1),
        cursor="",
    )
    return page.label, next((message for message in page.messages if message.ts == ts), None)


async def _channel(reach: Reach, slack: Slack, channel: str) -> SlackChannel | None:
    if is_channel_id(channel):
        return await _channel_by_id(reach, slack, channel)
    found = await slack_finds.channel_named(reach, channel)
    if found is not None or not channel or channel.startswith("#"):
        return found
    return await _channel_by_id(reach, slack, channel)


async def _channel_by_id(reach: Reach, slack: Slack, channel_id: str) -> SlackChannel | None:
    try:
        return await slack.channel(reach, channel_id)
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
