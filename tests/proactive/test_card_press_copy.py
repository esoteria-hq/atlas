"""A card's press kept in its run's Trace reaches the run's trace in Langfuse alone and once: the
worker sends it after the run's own copy, never a record Atlas can't yet tell went, and never one an
Admin gave up on (`.scratch/langfuse-live/issues/19-a-card-press-is-in-its-runs-trace.md`)."""

import asyncio
import json
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from atlas import paths
from atlas.integrations.providers import Providers
from atlas.proactive import trace_copy
from atlas.proactive.worker import Worker
from atlas.store import runs, trace_outbox, traces
from atlas.store.db import connect
from atlas.store.sessions import create_session
from atlas.store.usage import Usage
from tests.fakes.clock import MovableClock
from tests.fakes.fake_langfuse import ADDRESS, PUBLIC_KEY, SECRET_KEY, FakeLangfuse

type Json = dict[str, Any]

START = datetime(2026, 10, 10, 9, 0, tzinfo=UTC)


@pytest.fixture
def fake_langfuse(monkeypatch: pytest.MonkeyPatch) -> FakeLangfuse:
    paths.config_file().write_text(f"profile: dana\nlangfuse:\n  address: {ADDRESS}\n")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", PUBLIC_KEY)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", SECRET_KEY)
    return FakeLangfuse()


def begun_run(session_id: str, at: float) -> str:
    """A chat's run, still going."""
    with closing(connect()) as database:
        create_session(database, session_id, source="chat", model="gpt-6-luna", now=at)
        return runs.begin(
            database,
            session_id=session_id,
            task_id=None,
            trigger="chat",
            toolset="chat",
            surface="chat",
            prompt_version="v1",
            model="gpt-6-luna",
            now=at,
        ).id


def end(run_id: str, at: float) -> None:
    with closing(connect()) as database:
        runs.end(database, run_id, ending="answered", detail=None, usage=Usage(), now=at)


def ended_run(session_id: str, at: float) -> str:
    """A chat's run that ended 5 seconds after `at`."""
    run_id = begun_run(session_id, at)
    end(run_id, at + 5)
    return run_id


def pressed(run_id: str, *, final: bool, at: float, status: str = "sent") -> None:
    """A press of the run's card, kept in its Trace as `card_press_traces` keeps one: `final`
    unless Atlas can't tell yet whether it went."""
    with closing(connect()) as database:
        traces.card_pressed(
            database,
            run_id,
            call_id=f"{traces.CARD_PRESS}card-1:{START.timestamp() + 60}",
            name="email.send",
            arguments='{"to": ["priya@northwind.io"]}',
            output=f'{{"status": "{status}", "ran": true}}',
            ok=status == "sent",
            summary="Carried out on its card's press",
            started_at=START.timestamp() + 60,
            now=at,
            final=final,
        )


def _looks(fake_langfuse: FakeLangfuse, at: datetime) -> None:
    copy = trace_copy.copier(http=fake_langfuse.client)
    with closing(connect()) as database:
        asyncio.run(
            Worker(database, Providers(), MovableClock(at), kinds={}, after_look=[copy]).look()
        )


def _presses(fake_langfuse: FakeLangfuse, run_id: str) -> list[Json]:
    return [span for span in fake_langfuse.traces().get(run_id, []) if span["name"] == "email.send"]


def test_a_press_on_a_run_still_going_goes_once_after_the_run_is_copied(
    fake_langfuse: FakeLangfuse,
) -> None:
    run_id = begun_run("chat-1", START.timestamp())
    pressed(run_id, final=True, at=START.timestamp() + 70)

    _looks(fake_langfuse, START + timedelta(minutes=2))
    assert fake_langfuse.exports == []
    end(run_id, START.timestamp() + 130)
    for later in (3, 4, 5):
        _looks(fake_langfuse, START + timedelta(minutes=later))

    spans = fake_langfuse.traces()[run_id]
    [step] = _presses(fake_langfuse, run_id)
    # The run's root span went first, and the press under it.
    assert spans[0]["name"] == "chat run"
    assert step["parentSpanId"] == run_id[:16]


def test_a_press_atlas_cant_tell_went_waits_and_goes_once_final(
    fake_langfuse: FakeLangfuse,
) -> None:
    run_id = ended_run("chat-1", START.timestamp())
    pressed(run_id, final=False, at=START.timestamp() + 70, status="unknown")

    _looks(fake_langfuse, START + timedelta(minutes=2))
    _looks(fake_langfuse, START + timedelta(minutes=3))
    assert _presses(fake_langfuse, run_id) == []
    pressed(run_id, final=True, at=START.timestamp() + 300)
    _looks(fake_langfuse, START + timedelta(minutes=6))
    _looks(fake_langfuse, START + timedelta(minutes=7))

    [step] = _presses(fake_langfuse, run_id)
    said = {each["key"]: next(iter(each["value"].values())) for each in step["attributes"]}
    assert json.loads(json.loads(said["langfuse.observation.output"]))["final"] is True


def test_a_press_an_admin_discards_after_langfuse_refused_it_is_never_queued_again(
    fake_langfuse: FakeLangfuse,
) -> None:
    run_id = ended_run("chat-1", START.timestamp())
    _looks(fake_langfuse, START + timedelta(minutes=1))
    pressed(run_id, final=True, at=START.timestamp() + 70)
    fake_langfuse.refuse_next = 1
    _looks(fake_langfuse, START + timedelta(minutes=2))
    with closing(connect()) as database:
        [refused] = trace_outbox.refused(database)
        assert refused.what == "tool"
        assert trace_outbox.discard(database) == 1

    for later in (3, 4, 60):
        _looks(fake_langfuse, START + timedelta(minutes=later))

    assert _presses(fake_langfuse, run_id) == []
    with closing(connect()) as database:
        assert trace_outbox.backlog(database)[0] == 0
        assert trace_outbox.refused(database) == []


def test_a_press_whose_run_langfuse_refused_still_goes(fake_langfuse: FakeLangfuse) -> None:
    run_id = ended_run("chat-1", START.timestamp())
    fake_langfuse.refuse_next = 1
    _looks(fake_langfuse, START + timedelta(minutes=1))
    pressed(run_id, final=True, at=START.timestamp() + 70)

    _looks(fake_langfuse, START + timedelta(minutes=2))

    assert len(_presses(fake_langfuse, run_id)) == 1
