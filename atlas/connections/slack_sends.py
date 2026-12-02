"""Slack messages the rep approves: the `slack.send` card's payload, made once when Atlas proposes
a message (where it goes, resolved: a channel, a DM or a group DM, the thread it answers, the
names its mentions read as, and the files it shares, as file sources pinned them), what the rep
should know before approving it, the rep's edit of its words, and posting it as the rep from the
payload alone: with `chat.postMessage`, or with its files as one message (`slack_shares`); and
finding a posted message again by what it is, when Slack's answer to the post was lost
(`approvals.checked_sends`). Only an approved card posts, and only an approved card opens a DM or
group DM the rep doesn't have yet."""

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

# How much of the message a reply answers its card shows.
_PREVIEW_CHARS = 150
# How many pages of a conversation around a try Atlas reads looking for a message it posted
# before it says it can't tell: the window is minutes long, so one page nearly always holds it.
_MOST_PAGES = 5
# Slack's markup for notifying everyone in a conversation: @channel, @everyone, or @here (only
# those active now).
_EVERYONE = re.compile(r"<!(channel|everyone|here)(?:\|[^<>]*)?>")


class CantPost(Exception):
    """The message can't go where it was asked to; the message says why, for the model."""


class NobodyMatches(LookupError):
    """Nobody in the workspace matches a person the message was asked to go to."""

    def __init__(self, asked: str) -> None:
        super().__init__(asked)
        self.asked = asked


@dataclass(frozen=True)
class Unopened:
    """A DM or group DM the rep doesn't have yet, with `people` (the rep left out). Slack makes
    one only when it is opened, which only an approved card does, so proposing a message to it
    changes nothing in the rep's Slack."""

    people: tuple[SlackPerson, ...]


@dataclass(frozen=True)
class Sent:
    """A posted message: its ts (Slack's id for it) and its link; for files shared where Slack
    didn't say which message they went in, the first file's id and link."""

    ts: str
    link: str


async def with_people(
    reach: Reach, people: Sequence[str], thread_ts: str | None
) -> Place | Unopened:
    """The rep's DM with one person, or group DM with several, each an email, member id, full
    name or @handle, and the thread in it at `thread_ts`: the one the rep has, else one to open
    after Approve. Nothing is opened here. Raises NobodyMatches, CantPost (a thread in a
    conversation the rep doesn't have yet), slack_finds.Unclear, slack_finds.CutShort and
    ProviderError."""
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
        # Opening it gives the one the rep has (Slack's conversations.open), but a thread needs
        # the conversation now.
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
    """A `slack.send` card's payload, and the email addresses of the people a DM or group DM
    reaches (none for a channel), for the card's worth: looked up for the proposal and never kept,
    as Slack's terms allow no lasting copies."""

    payload: JsonObject
    reaching: list[str]


async def proposed(
    reach: Reach, to: Place | Unopened, text: str, files: Sequence[JsonObject] = ()
) -> Proposed:
    """The `slack.send` payload for `text` (Slack's markup) in the conversation at `to`, with
    `files` (as `file_sources.pin` gave them), as the rep's card shows it and as it will be
    posted; a DM or group DM the rep doesn't have yet reads as one they have, and its people are
    kept to open it with after Approve. Raises CantPost (an archived channel, a public channel
    the rep isn't in, a thread that isn't there) and ProviderError."""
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
        # The names the text's mentions read as, by member and channel id, for the card.
        "people": people,
        "channels": channels,
        "files": list(files),
    }
    if isinstance(to, Unopened):
        # The member ids the DM or group DM is opened with once the rep approves.
        payload["open_with"] = [person.member_id for person in to.people]
    elif members := directory.members_of(to.channel):
        # Who an open DM or group DM is with, as `open_with` says it of one not yet opened: the
        # conversation an Allow rule saved from either card covers (`send_rules.conversation`).
        payload["dm_members"] = members
    return Proposed(payload, reaching)


async def _place(
    reach: Reach, slack: Slack, directory: Directory, place: Place, text: str
) -> tuple[JsonObject, JsonObject | None]:
    """The payload's destination and thread for a conversation the rep has. Raises CantPost and
    ProviderError."""
    channel = place.channel
    if channel.archived:
        raise CantPost(f"#{channel.name} is archived, so nobody can post in it.")
    if channel.member is False:
        # Slack would refuse the post (`not_in_channel`) only once the rep approved it.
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
    """The payload's destination for a DM or group DM to open after Approve, as the rep will
    read it once it is: shared with another company when anyone in it is from one."""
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
    """The card in one line: `Slack message to #acme-deal in Acme`, `Slack reply to Priya Rao in
    Acme`."""
    destination = payload["destination"]
    to = str(destination["label"]).removeprefix("DM with ")
    what = "reply" if payload.get("thread") else "message"
    return f"Slack {what} to {to} in {payload['workspace']}"


def shown(payload: JsonObject) -> str:
    """The words as Slack will show them: @Name for a mention, #name for a channel."""
    return readable(payload["text"], payload.get("people", {}), payload.get("channels", {}))


def warnings(payload: JsonObject) -> list[str]:
    """What the rep should know before approving: the conversation is shared with another
    company, or the message notifies everyone in it (and how many people that is)."""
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
    """The payload with the rep's `words` (as the card shows them) as its text: each mention,
    channel, @here or link whose words they kept stays as it was; the rest is their own text."""
    text = written(words, payload["text"], payload.get("people", {}), payload.get("channels", {}))
    return {**payload, "text": text}


def checked(payload: JsonObject) -> bool:
    """Whether Atlas can find the message again once it is posted (`find_posted`): one with words,
    a file share's being its comment. Files shared with no words leave nothing to know it by."""
    return bool(payload.get("text"))


async def send(reach: Reach, payload: JsonObject) -> Sent:
    """Post the payload's text as the user, exactly as the card showed it, where it says (in its
    thread when it is a reply), with its files as one message when it has any, and find the posted
    message's link. Raises ProviderError when Slack refuses the message or a file couldn't be
    shared (nothing was), httpx errors when Slack didn't answer the post (it may have posted)."""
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
    """The message `send` posted, found by what it is: the user's own, where the payload says (in
    its thread for a reply), between `after` and `before`, saying the payload's words as Slack
    gives them back (`slack_text.same_words`), with files when it shares any. None when there is
    none, and when the DM or group DM it was to open was never opened: nothing is opened to look.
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
    """The id of the DM or group DM with the payload's people the user has; None when they have
    none. Raises slack_finds.CutShort and ProviderError."""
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
    """The ts of the user's message in the conversation (its thread, for a reply) between `after`
    and `before` saying the payload's words, with files when it shares any; None when there is
    none. Raises ProviderError, also when the conversation holds more than Atlas reads."""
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
    """The posted message's link, as Slack gives it, else made the way Slack makes them."""
    try:
        link = await reach.slack().posted_link(reach, channel_id, ts)
    except (ProviderError, httpx.HTTPError):
        link = ""
    return link or permalink(payload["workspace_address"], channel_id, ts, _thread_ts(payload))


async def _opened(reach: Reach, payload: JsonObject) -> str:
    """The id of the DM or group DM the payload's people are in, opened now the user approved.
    Raises ProviderError, saying nothing was sent, when Slack refuses or doesn't answer."""
    try:
        return await reach.slack().open_conversation(reach, list(payload["open_with"]))
    except httpx.HTTPError as error:
        raise ProviderError("failed", "Slack didn't answer, so nothing was sent.") from error


def _label(directory: Directory, channel: SlackChannel) -> str:
    """How the conversation reads to the rep: #acme-deal, DM with Priya Rao, or a group DM's
    people (Priya Rao, Sam Lee)."""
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
