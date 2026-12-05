"""Slack messages the user approves: the `slack.send` card's payload, and posting it as the user
from the payload alone."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx

from atlas.connections import slack_finds, slack_shares
from atlas.connections.clients import Slack
from atlas.connections.reach import Reach
from atlas.connections.slack_conversations import Place
from atlas.connections.slack_directory import Directory
from atlas.integrations.errors import ProviderError
from atlas.integrations.slack_text import readable, same_words, written
from atlas.integrations.slack_web import SlackChannel, SlackPerson, permalink

type JsonObject = dict[str, Any]

_PREVIEW_CHARS = 150
_MOST_PAGES = 5
# Slack's markup notifying everyone in a conversation: @channel, @everyone, or @here.
_EVERYONE = re.compile(r"<!(channel|everyone|here)(?:\|[^<>]*)?>")


class CantPost(Exception): ...


class NobodyMatches(LookupError):
    def __init__(self, asked: str) -> None:
        super().__init__(asked)
        self.asked = asked


@dataclass(frozen=True)
class Unopened:
    """Slack makes a DM only when it is opened, which only an approved card does."""

    people: tuple[SlackPerson, ...]


@dataclass(frozen=True)
class Sent:
    ts: str
    link: str


async def with_people(
    reach: Reach, people: Sequence[str], thread_ts: str | None
) -> Place | Unopened:
    """The one the user has, else one to open after Approve; nothing is opened here. Raises
    NobodyMatches, CantPost (a thread in one not yet opened), slack_finds.Unclear,
    slack_finds.CutShort and ProviderError."""
    found: dict[str, SlackPerson] = {}
    for asked in people:
        person = await slack_finds.the_person(reach, asked)
        if person is None:
            raise NobodyMatches(asked)
        found.setdefault(person.member_id, person)
    others = list(found.values())
    try:
        if len(others) == 1:
            channel = await slack_finds.dm_with(reach, others[0].member_id)
        else:
            channel = await slack_finds.group_dm_with(reach, others)
    except slack_finds.CutShort:
        # Slack's conversations.open gives the one the user has, but a thread needs it now.
        if thread_ts is not None:
            raise
        channel = None
    if channel is not None:
        return Place(await reach.slack().channel(reach, channel.channel_id), thread_ts)
    if thread_ts is not None:
        raise CantPost("Slack has no such thread.")
    return Unopened(tuple(others))


@dataclass(frozen=True)
class Proposed:
    """The emails are looked up for the proposal and never kept: Slack's terms allow no lasting
    copies."""

    payload: JsonObject
    reaching: list[str]


async def proposed(
    reach: Reach, to: Place | Unopened, text: str, files: Sequence[JsonObject] = ()
) -> Proposed:
    """A DM or group DM the user doesn't have yet reads as one they have, opened after Approve.
    Raises CantPost (an archived channel, a public channel the user isn't in, a missing thread)
    and ProviderError."""
    slack = reach.slack()
    directory = Directory(reach, slack)
    if isinstance(to, Unopened):
        await directory.learn([], [], [text])
        destination, thread = _unopened(reach, to), None
        reaching = [person.email for person in to.people if person.email]
    else:
        destination, thread = await _place(reach, slack, directory, to, text)
        reaching = directory.addresses_in(to.channel)
    people, channels = directory.names_in(text)
    payload: JsonObject = {
        "workspace": reach.connection.workspace_name,
        "workspace_address": reach.connection.workspace_address,
        "destination": destination,
        "thread": thread,
        "text": text,
        "people": people,
        "channels": channels,
        "files": list(files),
    }
    if isinstance(to, Unopened):
        payload["open_with"] = [person.member_id for person in to.people]
    elif members := directory.members_of(to.channel):
        payload["dm_members"] = members
    return Proposed(payload, reaching)


async def _place(
    reach: Reach, slack: Slack, directory: Directory, place: Place, text: str
) -> tuple[JsonObject, JsonObject | None]:
    channel = place.channel
    if channel.archived:
        raise CantPost(f"#{channel.name} is archived, so nobody can post in it.")
    if channel.member is False:
        # Slack would refuse the post (`not_in_channel`) only once the user approved it.
        raise CantPost(
            f"The user isn't in #{channel.name}, so Atlas can't post there. The user can join"
            " it in Slack first, then ask again."
        )
    start = None
    if place.thread_ts is not None:
        start = await slack.thread_start(reach, channel.channel_id, place.thread_ts)
        if start is None:
            raise CantPost("Slack has no such thread.")
    authors, texts = ([start.author_id], [text, start.text]) if start else ([], [text])
    await directory.learn([channel], authors, texts)
    destination = {
        "channel_id": channel.channel_id,
        "label": _label(directory, channel),
        "kind": _kind(channel),
        "shared": channel.shared,
        "members": channel.members,
    }
    if start is None:
        return destination, None
    thread = {
        "thread_ts": start.thread_ts or start.ts,
        "author": directory.name(start.author_id, start.username),
        "preview": _cut(directory.readable(start.text), _PREVIEW_CHARS),
    }
    return destination, thread


def _unopened(reach: Reach, to: Unopened) -> JsonObject:
    names = [person.name for person in to.people]
    workspace = reach.connection.workspace
    return {
        "channel_id": None,
        "label": f"DM with {names[0]}" if len(names) == 1 else ", ".join(names),
        "kind": "dm" if len(names) == 1 else "group_dm",
        "shared": workspace is not None
        and any(person.team not in ("", workspace.id) for person in to.people),
        "members": len(names) + 1,
    }


def summary(payload: JsonObject) -> str:
    destination = payload["destination"]
    to = str(destination["label"]).removeprefix("DM with ")
    what = "reply" if payload.get("thread") else "message"
    return f"Slack {what} to {to} in {payload['workspace']}"


def shown(payload: JsonObject) -> str:
    return readable(payload["text"], payload.get("people", {}), payload.get("channels", {}))


def warnings(payload: JsonObject) -> list[str]:
    destination = payload["destination"]
    found = ["Shared with another company"] if destination["shared"] else []
    notified = {match.group(1) for match in _EVERYONE.finditer(payload["text"])}
    if notified:
        members = destination.get("members")
        if notified - {"here"}:
            who, how_many = "everyone", f"{members} people"
        else:
            who, how_many = "everyone active", f"up to {members} people"
        counted = f" ({how_many})" if members is not None else ""
        found.append(f"Notifies {who} in {destination['label']}{counted}")
    return found


def edited(payload: JsonObject, words: str) -> JsonObject:
    """Each mention, channel, @here or link whose words the user kept stays as it was."""
    text = written(words, payload["text"], payload.get("people", {}), payload.get("channels", {}))
    return {**payload, "text": text}


def checked(payload: JsonObject) -> bool:
    return bool(payload.get("text"))


async def send(reach: Reach, payload: JsonObject) -> Sent:
    """Raises ProviderError when Slack refuses the message or a file couldn't be shared (nothing
    was); httpx errors when Slack didn't answer the post (it may have posted)."""
    slack = reach.slack()
    channel_id = payload["destination"]["channel_id"] or await _opened(reach, payload)
    thread_ts = _thread_ts(payload)
    if files := payload.get("files"):
        shared = await slack_shares.share(reach, files, channel_id, payload["text"], thread_ts)
        if shared.ts is None:
            return Sent(shared.file_id, shared.link)
        ts = shared.ts
    else:
        ts = await slack.post(reach, channel_id, payload["text"], thread_ts=thread_ts)
    return Sent(ts, await _link(reach, payload, channel_id, ts))


async def find_posted(
    reach: Reach, payload: JsonObject, *, after: datetime, before: datetime
) -> Sent | None:
    """None when there is none, or the DM it was to open never was: nothing is opened to look.
    Raises ProviderError when Slack can't say."""
    try:
        channel_id = payload["destination"]["channel_id"] or await _existing(reach, payload)
        if channel_id is None:
            return None
        found = await _posted_in(reach, channel_id, payload, after=after, before=before)
    except slack_finds.CutShort as error:
        raise ProviderError("failed", str(error)) from error
    except httpx.HTTPError as error:
        raise ProviderError("failed", "Slack didn't answer.") from error
    return None if found is None else Sent(found, await _link(reach, payload, channel_id, found))


async def _existing(reach: Reach, payload: JsonObject) -> str | None:
    slack = reach.slack()
    member_ids = [str(member) for member in payload["open_with"]]
    if len(member_ids) == 1:
        found = await slack_finds.dm_with(reach, member_ids[0])
    else:
        people = [await slack.person(reach, member) for member in member_ids]
        found = await slack_finds.group_dm_with(reach, people)
    return found.channel_id if found else None


async def _posted_in(
    reach: Reach, channel_id: str, payload: JsonObject, *, after: datetime, before: datetime
) -> str | None:
    slack = reach.slack()
    me = (await slack.person_by_email(reach, reach.account)).member_id
    thread_ts, words = _thread_ts(payload), str(payload["text"])
    shares = bool(payload.get("files"))
    cursor = ""
    for _ in range(_MOST_PAGES):
        if thread_ts is None:
            page = await slack.history(reach, channel_id, cursor=cursor, after=after, before=before)
        else:
            page = await slack.replies(
                reach, channel_id, thread_ts, cursor=cursor, after=after, before=before
            )
        for message in page.messages:
            if (
                message.author_id == me
                and bool(message.files) == shares
                and same_words(words, message.text)
            ):
                return message.ts
        if not page.more or not page.cursor:
            return None
        cursor = page.cursor
    raise ProviderError(
        "failed", f"Slack holds more than {_MOST_PAGES} pages of messages around the try."
    )


def _thread_ts(payload: JsonObject) -> str | None:
    thread = payload.get("thread")
    return str(thread["thread_ts"]) if thread else None


async def _link(reach: Reach, payload: JsonObject, channel_id: str, ts: str) -> str:
    try:
        link = await reach.slack().posted_link(reach, channel_id, ts)
    except (ProviderError, httpx.HTTPError):
        link = ""
    return link or permalink(payload["workspace_address"], channel_id, ts, _thread_ts(payload))


async def _opened(reach: Reach, payload: JsonObject) -> str:
    try:
        return await reach.slack().open_conversation(reach, list(payload["open_with"]))
    except httpx.HTTPError as error:
        raise ProviderError("failed", "Slack didn't answer, so nothing was sent.") from error


def _label(directory: Directory, channel: SlackChannel) -> str:
    if channel.kind == "mpim":
        return ", ".join(directory.others_in(channel)) or directory.place(channel)
    return directory.place(channel)


def _kind(channel: SlackChannel) -> str:
    if channel.kind == "im":
        return "dm"
    if channel.kind == "mpim":
        return "group_dm"
    return "private_channel" if channel.private else "channel"


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else f"{text[: limit - 1].rstrip()}…"
