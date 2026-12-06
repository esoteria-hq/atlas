"""The newest Slack message someone else wrote in one channel, by Slack's own time."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas.store import observations
from atlas.store.db import connect
from atlas.store.observations import Observation


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        yield database


def _told(database: sqlite3.Connection, channel: str, ts: str, *, from_user: bool = False) -> None:
    observations.receive(
        database,
        Observation(
            "slack.thread",
            "slack-1",
            f"{channel}:{ts}",
            ts,
            float(ts),
            {"message_ts": ts, "from_user": from_user},
        ),
        now=float(ts),
    )


def test_only_the_channels_own_messages_from_others_count(database: sqlite3.Connection) -> None:
    _told(database, "C1", "1700000000.000100")
    _told(database, "C1", "1700000300.000200", from_user=True)
    _told(database, "C10", "1700000500.000300")
    _told(database, "C1;", "1700000600.000400")
    _told(database, "C2", "1700000700.000500")

    assert observations.newest_slack_message(database, "slack-1", "C1") == "C1:1700000000.000100"
    assert observations.newest_slack_message(database, "slack-1", "C10") == "C10:1700000500.000300"
    assert observations.newest_slack_message(database, "slack-1", "C3") is None
    assert observations.newest_slack_message(database, "slack-2", "C1") is None
