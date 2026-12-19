"""Searching the user's Slack in one connected workspace: the messages Slack's search finds, made
readable."""

from dataclasses import dataclass
from datetime import date, datetime

from atlas.connections import slack_finds
from atlas.connections.clients import Slack
from atlas.connections.reach import Reach
from atlas.connections.slack_directory import Directory
from atlas.integrations.errors import ProviderError
from atlas.integrations.slack_text import moment
from atlas.integrations.slack_web import SlackMatch, is_channel_id, is_member_id


class NotHere(LookupError): ...


@dataclass(frozen=True)
class Wanted:
    """Neither the day after nor the day before is included, as in Slack's search."""

    words: str | None = None
    person: str | None = None
    channel: str | None = None
    after: date | None = None
    before: date | None = None


@dataclass(frozen=True)
class FoundMessage:
    channel_id: str
    channel: str
    shared: bool
    author: str
    at: datetime
    text: str
    ts: str
    thread_ts: str | None
    files: list[tuple[str, str]]
    link: str
    by_the_user: bool = False


@dataclass(frozen=True)
class Found:
    messages: list[FoundMessage]
    total: int


async def search(reach: Reach, wanted: Wanted, *, limit: int) -> Found:
    """The newest `limit` matches; none when the person asked for isn't in the workspace. Raises
    NotHere, slack_finds.Unclear, slack_finds.CutShort and ProviderError."""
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
    if person is None or not (trimmed := person.strip()):
        return ""
    if is_member_id(trimmed):
        return f"from:<@{trimmed}>"
    clean = trimmed.removeprefix("@")
    if "@" in clean:
        return await _author_by_email(reach, slack, trimmed.lower())
    has_space = any(ch.isspace() for ch in clean)
    if trimmed.startswith("@") and not has_space:
        return f"from:@{clean}"
    return await _author_by_name(reach, clean, has_space=has_space)


async def _author_by_email(reach: Reach, slack: Slack, email: str) -> str | None:
    try:
        found = await slack.person_by_email(reach, email)
    except ProviderError as error:
        if error.kind == "not_found":
            return None
        raise
    return f"from:<@{found.member_id}>"


async def _author_by_name(reach: Reach, clean: str, *, has_space: bool) -> str | None:
    found = await slack_finds.the_person(reach, clean)
    if found is None:
        return None if has_space else f"from:@{clean}"
    if not has_space and found.handle == clean:
        return f"from:@{clean}"
    return f"from:<@{found.member_id}>"


def _query(wanted: Wanted, author: str, where: str) -> str:
    parts = [wanted.words or "", author, where]
    if wanted.after:
        parts.append(f"after:{wanted.after.isoformat()}")
    if wanted.before:
        parts.append(f"before:{wanted.before.isoformat()}")
    return " ".join(part for part in parts if part)


async def _where(reach: Reach, slack: Slack, place: str | None) -> str | None:
    """Slack's `in:` forms: `in:#name` for a channel, `in:<@U…>` for a DM
    (docs.slack.dev/reference/methods/search.messages)."""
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
