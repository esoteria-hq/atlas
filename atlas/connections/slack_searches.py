"""Searching the rep's Slack in one connected workspace: the messages Slack's search finds, made
readable, with names for member and channel codes (`slack_directory`: looked up for one call
only, as Slack's terms allow no lasting copies). Where it was written becomes one of the forms
Slack documents for `search.messages`: `in:#name` for a channel or group DM, `in:<@U…>` for a DM
(docs.slack.dev/reference/methods/search.messages). A channel id names one workspace's channel, so
a workspace without it isn't searched (NotHere)."""

from dataclasses import dataclass
from datetime import date, datetime

from atlas.connections import slack_finds
from atlas.connections.clients import Slack
from atlas.connections.reach import Reach
from atlas.connections.slack_directory import Directory
from atlas.integrations.errors import ProviderError
from atlas.integrations.slack_text import moment
from atlas.integrations.slack_web import SlackMatch, is_channel_id, is_member_id


class NotHere(LookupError):
    """The channel asked for by id isn't in this workspace, or the rep can't see it; the message
    says which, in Slack's words."""


@dataclass(frozen=True)
class Wanted:
    """What to search for: words (Slack's modifiers allowed), and who wrote it (an email, a
    member id or a handle), where (a channel's name or id, or a person's `@handle` or member id
    for the rep's DM with them), and the days after and before which it was written (neither day
    included, as in Slack)."""

    words: str | None = None
    person: str | None = None
    channel: str | None = None
    after: date | None = None
    before: date | None = None


@dataclass(frozen=True)
class FoundMessage:
    channel_id: str
    # The channel as the rep reads it: `#acme-deal`, `DM with Priya Rao`, `Group DM with Priya
    # Rao, Sam Lee` (everyone in it but the rep).
    channel: str
    shared: bool
    author: str
    at: datetime
    text: str
    ts: str
    thread_ts: str | None
    files: list[tuple[str, str]]
    link: str
    # The user wrote it (`Directory.by_the_user`).
    by_the_user: bool = False


@dataclass(frozen=True)
class Found:
    messages: list[FoundMessage]
    # How many messages match in the workspace, of which `messages` are the newest.
    total: int


async def search(reach: Reach, wanted: Wanted, *, limit: int) -> Found:
    """The newest `limit` messages matching `wanted` in the workspace; none when the person
    asked for by email, or the one whose DM is asked for, isn't in it. Raises NotHere,
    slack_finds.Unclear, slack_finds.CutShort and ProviderError."""
    slack = reach.slack()
    author = await _author(reach, slack, wanted.person)
    where = await _where(reach, slack, wanted.channel)
    if author is None or where is None:
        return Found([], 0)
    page = await slack.search(reach, _query(wanted, author, where), count=limit)
    directory = Directory(reach, slack)
    await directory.learn(
        (match.channel for match in page.matches),
        (match.author_id for match in page.matches),
        (match.text for match in page.matches),
    )
    return Found([_found(match, directory) for match in page.matches], page.total)


async def _author(reach: Reach, slack: Slack, person: str | None) -> str | None:
    """Slack's `from:` modifier for `person` (empty for nobody); None when they are given by an
    email nobody in the workspace has."""
    if person is None:
        return ""
    if is_member_id(person):
        return f"from:<@{person}>"
    if "@" not in person.removeprefix("@"):
        return f"from:@{person.removeprefix('@')}"
    try:
        found = await slack.person_by_email(reach, person.lower())
    except ProviderError as error:
        if error.kind == "not_found":
            return None
        raise
    return f"from:<@{found.member_id}>"


def _query(wanted: Wanted, author: str, where: str) -> str:
    """Slack's search query: the words, then its modifiers."""
    parts = [wanted.words or "", author, where]
    if wanted.after:
        parts.append(f"after:{wanted.after.isoformat()}")
    if wanted.before:
        parts.append(f"before:{wanted.before.isoformat()}")
    return " ".join(part for part in parts if part)


async def _where(reach: Reach, slack: Slack, place: str | None) -> str | None:
    """Slack's `in:` modifier for a channel's name or id, or a person's @handle or member id for
    the rep's DM with them (empty for anywhere); None when nobody there has the handle. Raises
    NotHere for a channel id the workspace doesn't have."""
    if place is None:
        return ""
    if is_member_id(place):
        return f"in:<@{place}>"
    if place.startswith("@"):
        person = await slack_finds.the_person(reach, place)
        return f"in:<@{person.member_id}>" if person else None
    if not is_channel_id(place):
        return f"in:#{place.removeprefix('#')}"
    try:
        channel = await slack.channel(reach, place)
    except ProviderError as error:
        if error.kind == "not_found":
            raise NotHere(str(error)) from error
        raise
    if channel.kind == "im":
        return f"in:<@{channel.name}>"
    return f"in:#{channel.name}"


def _found(match: SlackMatch, directory: Directory) -> FoundMessage:
    return FoundMessage(
        channel_id=match.channel.channel_id,
        channel=directory.place(match.channel),
        shared=match.channel.shared,
        author=directory.name(match.author_id, match.username),
        at=moment(match.ts),
        text=directory.readable(match.text),
        ts=match.ts,
        thread_ts=match.thread_ts,
        files=match.files,
        link=match.link,
        by_the_user=directory.by_the_user(match.author_id),
    )
