"""A desktop beat with no session (an error logged with no chat open) lasts 90 days, gone in the
worker's pass that drops job runs' old calls; one with a session goes only with its session."""

import asyncio
from contextlib import closing
from datetime import UTC, datetime, timedelta

from atlas.integrations.providers import Providers
from atlas.proactive import trace_copy
from atlas.proactive.worker import Worker
from atlas.store import desktop_beats
from atlas.store.db import connect
from atlas.store.sessions import create_session
from tests.fakes.clock import MovableClock

NOW = datetime(2026, 10, 10, 9, 0, tzinfo=UTC)


def _look(at: datetime) -> None:
    """One look of the worker, its Traces' copy after it (no Langfuse: nothing is sent)."""
    with closing(connect()) as database:
        worker = Worker(
            database, Providers(), MovableClock(at), kinds={}, after_look=[trace_copy.copier()]
        )
        asyncio.run(worker.look())


def _left() -> list[str]:
    with closing(connect()) as database:
        return [beat.detail for beat in desktop_beats.since(database, 0)]


def test_a_beat_with_no_session_goes_after_90_days_and_one_with_a_session_stays() -> None:
    with closing(connect()) as database:
        session_id = "s-1"
        create_session(database, session_id, source="chat", model="m", now=1.0)
        old = (NOW - timedelta(days=91)).timestamp()
        recent = (NOW - timedelta(days=89)).timestamp()
        desktop_beats.keep(
            database,
            [
                desktop_beats.Beat("desktop.error", old, None, "old, no chat"),
                desktop_beats.Beat("desktop.error", old, session_id, "old, in a chat"),
                desktop_beats.Beat("desktop.error", recent, None, "recent, no chat"),
            ],
        )

    _look(NOW)

    assert _left() == ["old, in a chat", "recent, no chat"]


def test_a_beat_naming_a_session_that_is_gone_goes_after_90_days_as_one_with_none() -> None:
    # An error logged while a just-deleted chat was still on screen, or held through an outage
    # and delivered after its chat was deleted: it can join no run, so it is kept as session-less.
    with closing(connect()) as database:
        create_session(database, "s-kept", source="chat", model="m", now=1.0)
        old = (NOW - timedelta(days=91)).timestamp()
        desktop_beats.keep(
            database,
            [
                desktop_beats.Beat("desktop.error", old, "s-deleted", "old, its chat gone"),
                desktop_beats.Beat("desktop.error", old, "s-kept", "old, its chat kept"),
            ],
        )

    _look(NOW)

    assert _left() == ["old, its chat kept"]
