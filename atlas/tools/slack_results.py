"""What the Slack tools share: which connected workspace a message link or a conversation is in,
a message's thread, text cut to fit, and a call's answer or why not in words. Which workspaces a
call means (`in_workspace`) and the file a Slack id or link names (`posted`) the tools take from
`connections.slack_files` directly."""

import asyncio
from collections.abc import Awaitable

import httpx

from atlas.connections import slack_conversations
from atlas.connections.reach import Reach
from atlas.connections.slack_conversations import Asked, NoDm, Place
from atlas.connections.slack_files import listed
from atlas.connections.slack_finds import CutShort, Unclear
from atlas.integrations.errors import ProviderError
from atlas.integrations.slack_web import is_channel_id, message_link
from atlas.text_security import redact
from atlas.tools.registry import JsonObject

# One message's text, and all of a result's messages, as sent to the model, in characters; the
# rest is cut, mostly within the 40,000 bytes a result reaches the model whole
# (`task_sources.SOURCE_BYTES`).
MESSAGE_CHARS, RESULT_CHARS = 4_000, 32_000
# What a read or found message the user wrote carries: the model sees which are theirs, and
# `SubmitUserFact` hands over only those (`atlas.tools.slack_read_by_the_run`).
BY_THE_USER = {"by_the_user": True}


class Refused(Exception):
    """A Slack tool can't do what it was asked; the message tells the model why."""


async def answer_or_why[T](request: Awaitable[T], *refusals: type[Exception]) -> T | str:
    """What `request` gives, or why not in words for the model: Slack's refusal, one of
    `refusals`, or that Slack didn't answer."""
    try:
        return await request
    except Exception as error:
        if (why := why_not(error, *refusals)) is None:
            raise
        return why


def why_not(error: Exception, *refusals: type[Exception]) -> str | None:
    """Why a Slack request failed, in words for the model, as `answer_or_why` says it; None for
    an error that is neither Slack's nor one of `refusals`."""
    if isinstance(error, (ProviderError, *refusals)):
        return str(error)
    if isinstance(error, httpx.HTTPError):
        return "Slack didn't answer."
    return None


def in_link(reaches: list[Reach], link: str) -> tuple[Asked, list[Reach]]:
    """The thread a message's link points at, and the connected workspace it is in. Raises
    Refused for anything but a Slack message link in a connected workspace."""
    found = message_link(link)
    if found is None:
        raise Refused(
            "That isn't a Slack message link; one looks like"
            " https://acme.slack.com/archives/C0123ABCD/p1760000000000200."
        )
    there = [reach for reach in reaches if reach.connection.workspace_address == found.address]
    if not there:
        raise Refused(
            f"{found.address} isn't a connected Slack workspace. Connected: {listed(reaches)}."
        )
    return Asked(channel=found.channel_id, thread_ts=found.thread_ts or found.ts), there


async def located(reaches: list[Reach], asked: Asked) -> tuple[Reach, Place]:
    """The one workspace of `reaches` the conversation is in, and where. Raises Refused saying
    why when it is in none, or in several."""
    looked = await asyncio.gather(*(_locate(reach, asked) for reach in reaches))
    found = [(reach, place) for reach, place in looked if isinstance(place, Place)]
    if len(found) == 1:
        return found[0]
    if found:
        where = " and ".join(reach.connection.workspace_name for reach, _ in found)
        raise Refused(f"{_sought(asked)} is in {where}: say which with workspace.")
    problems = [(reach, why) for reach, why in looked if isinstance(why, str)]
    if len(reaches) == 1 and problems:
        raise Refused(problems[0][1])
    missing = [reach for reach, place in looked if place is None]
    notes: list[str] = []
    if missing:
        person = asked.person
        notes.append(nobody(person, missing) if person is not None else _no_channel(asked, missing))
    raise Refused(
        " ".join([*notes, *(f"{r.connection.workspace_name}: {why}" for r, why in problems)])
    )


def nobody(person: str, reaches: list[Reach]) -> str:
    """What to tell the model when nobody in these workspaces matches `person`."""
    where = " or ".join(reach.connection.workspace_name for reach in reaches)
    return (
        f"Atlas found nobody matching {person} in {where}; FindSlackPeopleAndChannels finds people"
        " by name or email."
    )


async def _locate(reach: Reach, asked: Asked) -> tuple[Reach, Place | str | None]:
    """Where the conversation is in one workspace; None when it isn't there, or why Atlas
    couldn't look."""
    return reach, await answer_or_why(
        slack_conversations.locate(reach, asked), Unclear, NoDm, CutShort
    )


def _sought(asked: Asked) -> str:
    if asked.person is not None:
        return asked.person
    channel = asked.channel or ""
    return channel if is_channel_id(channel) else f"#{channel.removeprefix('#')}"


def _no_channel(asked: Asked, reaches: list[Reach]) -> str:
    where = " or ".join(reach.connection.workspace_name for reach in reaches)
    return (
        f"Atlas found no channel {_sought(asked)} in {where}: there is none, or it is private"
        " and the user isn't in it."
    )


def message_chars(shown: int) -> int:
    """How much of each message's text fits when `shown` messages share a result."""
    return min(MESSAGE_CHARS, RESULT_CHARS // max(1, shown))


def thread(thread_ts: str | None, ts: str, replies: int | None = None) -> JsonObject | None:
    """The thread a message is in: the ts of its first message, whether this one replies in it
    or starts it, and how many replies it has, when Slack said."""
    if thread_ts is None:
        return None
    found: JsonObject = {"thread_ts": thread_ts, "reply": thread_ts != ts}
    if replies is not None:
        found["replies"] = replies
    return found


def cut(text: str, limit: int) -> str:
    text = redact(text)
    if len(text) <= limit:
        return text
    return f"{text[:limit]}\n[Cut: {len(text) - limit} more characters.]"
