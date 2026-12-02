"""Bounded current Slack snapshots are readable evidence, never permission."""

import hashlib
import json
from collections.abc import Callable
from dataclasses import asdict
from typing import Any

from atlas.connections.reach import Reach
from atlas.connections.slack_conversations import Place, read
from atlas.integrations.errors import ProviderError
from atlas.integrations.slack_web import SlackMessage


def product(route: str, resource: str) -> str:
    return "slack-thread:" + route + ":" + resource


def fingerprint(snapshot: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()


async def snapshot(
    reach: Reach,
    channel: str,
    root: str,
    *,
    deleted: bool = False,
    on_message: Callable[[SlackMessage], None] | None = None,
) -> dict[str, Any]:
    place = Place(await reach.slack().channel(reach, channel), root)
    try:
        current = await read(
            reach, place, after=None, before=None, cursor="", on_message=on_message
        )
    except ProviderError as error:
        if error.kind != "not_found" or not deleted:
            raise
        return {
            "current_conversation": None,
            "source_deleted": True,
            "complete_history": False,
            "source_reference": {
                "connection_id": reach.connection.id,
                "channel_id": channel,
                "thread_ts": root,
            },
            "meaning": (
                "The signed deletion and readable channel show this thread is absent. "
                "Its goal may still be unfinished."
            ),
        }
    content = asdict(current)
    for message in content["messages"]:
        message["at"] = message["at"].isoformat()
    return {
        "current_conversation": content,
        "complete_history": False,
        "source_reference": {
            "connection_id": reach.connection.id,
            "channel_id": channel,
            "thread_ts": root,
        },
    }
