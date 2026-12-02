"""The Slack messages a run read: each message a `ReadSlackConversation` or `SearchSlack` result in
its session showed, as that result's JSON holds it. `SubmitUserFact` checks a Slack message the
user wrote against these instead of reading Slack's history again, which Slack lets an app outside
its Marketplace do about once a minute (docs/adr/2026-10-31-each-source-is-read-by-one-job.md). Only
a result's own fields count: a message's text is a string inside it, so nothing a message says can
pose as another message, nor as one the user wrote."""

import json
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, cast

from atlas.integrations.slack_web import MessageLink, message_link
from atlas.tool_names import old_names

# With their old names, which a run that began before they were renamed stored its results under.
_READS = tuple(
    name for tool in ("ReadSlackConversation", "SearchSlack") for name in (tool, *old_names(tool))
)
_DECODER = json.JSONDecoder()


@dataclass(frozen=True)
class SlackRead:
    """One Slack message as a run read it: its link, its `ts`, the conversation as the user reads
    it (`#deals`, `DM with Priya Rao`), its text as shown, and whether the user wrote it."""

    link: str
    ts: str
    place: str
    text: str
    by_the_user: bool


def read_by_the_run(database: sqlite3.Connection, session_id: str, link: str) -> SlackRead | None:
    """The message `link` points at, as the run of `session_id` last read it; None when no Slack
    result of the run showed it, or `link` is no Slack message link."""
    wanted = message_link(link)
    if wanted is None:
        return None
    rows = database.execute(
        "SELECT content FROM messages WHERE session_id = ? AND role = 'tool'"
        f" AND tool_name IN ({','.join('?' * len(_READS))}) ORDER BY id DESC",
        (session_id, *_READS),
    )
    for (content,) in rows:
        for read in _messages(str(content or "")):
            if _same(message_link(read.link), wanted):
                return read
    return None


def _messages(content: str) -> Iterator[SlackRead]:
    """The messages of one Slack result; none for an error or anything else."""
    try:
        result, _ = _DECODER.raw_decode(content)
    except ValueError:
        return
    if not isinstance(result, dict):
        return
    result = cast(dict[str, Any], result)
    conversation = result.get("channel")
    for message in cast(list[object], result.get("messages") or []):
        if not isinstance(message, dict):
            continue
        message = cast(dict[str, Any], message)
        place = message.get("channel", conversation)
        fields = (message.get("link"), message.get("ts"), place, message.get("text"))
        if all(isinstance(field, str) for field in fields):
            link, ts, place, text = cast(tuple[str, str, str, str], fields)
            yield SlackRead(link, ts, place, text, message.get("by_the_user") is True)


def _same(found: MessageLink | None, wanted: MessageLink) -> bool:
    """Whether two links point at one message: one workspace, conversation and `ts`, whatever
    thread either names."""
    return found is not None and (found.address, found.channel_id, found.ts) == (
        wanted.address,
        wanted.channel_id,
        wanted.ts,
    )
