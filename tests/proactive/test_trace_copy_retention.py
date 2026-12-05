"""Langfuse trace and dataset retention after deletion, expiry and Forget everything."""

import asyncio
from contextlib import closing
from datetime import UTC, datetime, timedelta

from atlas.store import runs, trace_outbox, traces
from atlas.store.db import connect
from atlas.store.sessions import delete_session
from tests.fakes.clock import MovableClock
from tests.fakes.fake_langfuse import FakeLangfuse
from tests.fakes.fake_openai import FakeOpenAI
from tests.proactive.trace_copy_cases import START
from tests.proactive.trace_copy_cases import answer as _answer
from tests.proactive.trace_copy_cases import fake_langfuse as fake_langfuse
from tests.proactive.trace_copy_cases import looks as _looks
from tests.trace_command_cases import chat


def _copied_chat(fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse, clock: MovableClock) -> str:
    """A chat whose one run's Trace has reached Langfuse; returns the session's id."""
    fake_openai.reply(_answer("March."))
    session_id = chat(fake_openai, "When does Acme renew?")
    _looks(fake_langfuse, clock)
    assert len(fake_langfuse.traces()) == 1
    return session_id


def _test_item(fake_langfuse: FakeLangfuse, trace_id: str) -> None:
    fake_langfuse.datasets["renewals"][f"item-{trace_id}"] = {
        "id": f"item-{trace_id}",
        "datasetName": "renewals",
        "sourceTraceId": trace_id,
    }


def test_deleting_a_chat_deletes_its_copy_and_its_test_items_from_langfuse(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    clock = MovableClock(START)
    session_id = _copied_chat(fake_openai, fake_langfuse, clock)
    [trace_id] = fake_langfuse.traces()
    _test_item(fake_langfuse, trace_id)
    with closing(connect()) as database:
        delete_session(database, session_id)

    _looks(fake_langfuse, clock)

    assert fake_langfuse.deleted == [trace_id]
    assert fake_langfuse.datasets["renewals"] == {}


def test_a_copy_is_deleted_from_langfuse_after_90_days_but_its_test_items_stay(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    clock = MovableClock(START)
    _copied_chat(fake_openai, fake_langfuse, clock)
    [trace_id] = fake_langfuse.traces()
    _test_item(fake_langfuse, trace_id)

    clock.now = START + timedelta(days=89)
    _looks(fake_langfuse, clock)
    assert fake_langfuse.deleted == []
    clock.now = START + timedelta(days=91)
    _looks(fake_langfuse, clock)

    assert fake_langfuse.deleted == [trace_id]
    assert list(fake_langfuse.datasets["renewals"]) == [f"item-{trace_id}"]
    with closing(connect()) as database:
        # The Trace in the profile lasts as long as its session.
        assert runs.find(database, trace_id) is not None


def test_a_deletion_asked_while_langfuse_is_down_is_sent_when_it_is_back(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    clock = MovableClock(START)
    session_id = _copied_chat(fake_openai, fake_langfuse, clock)
    [trace_id] = fake_langfuse.traces()
    with closing(connect()) as database:
        delete_session(database, session_id)
    fake_langfuse.down = True
    _looks(fake_langfuse, clock)

    fake_langfuse.down = False
    clock.now = START + timedelta(minutes=5)
    _looks(fake_langfuse, clock)

    assert fake_langfuse.deleted == [trace_id]


def test_forgetting_everything_deletes_every_copy_from_langfuse(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    clock = MovableClock(START)
    _copied_chat(fake_openai, fake_langfuse, clock)
    [trace_id] = fake_langfuse.traces()
    with closing(connect()) as database:
        traces.forget_all(database, profile="dana", now=START.timestamp())

    _looks(fake_langfuse, clock)

    assert fake_langfuse.deleted == [trace_id]


def test_a_deletion_langfuse_refuses_is_kept_for_an_admin(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    clock = MovableClock(START)
    session_id = _copied_chat(fake_openai, fake_langfuse, clock)
    with closing(connect()) as database:
        delete_session(database, session_id)
    fake_langfuse.answer_next = [400]

    _looks(fake_langfuse, clock)

    with closing(connect()) as database:
        [refused] = trace_outbox.refused(database)
    assert refused.what == "delete" and fake_langfuse.deleted == []


def test_a_run_sent_late_goes_from_langfuse_90_days_after_it_ran(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    fake_openai.reply(_answer("March."))
    chat(fake_openai, "When does Acme renew?")
    with closing(connect()) as database:
        [run] = runs.recent(database)
    clock = MovableClock(datetime.fromtimestamp(run.started_at, UTC) + timedelta(days=60))
    _looks(fake_langfuse, clock)
    assert fake_langfuse.deleted == []

    clock.now = datetime.fromtimestamp(run.started_at, UTC) + timedelta(days=91)
    _looks(fake_langfuse, clock)

    assert fake_langfuse.deleted == [run.id]


def test_deleting_a_source_chat_also_deletes_its_experiment_trace(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    from tests.api.test_test_sets import saved_then_rerun

    fake_openai.reply(_answer("March."))
    session_id = chat(fake_openai, "When does Acme renew?")
    with closing(connect()) as database:
        [run] = runs.recent(database)
    fake_openai.reply("March, per the contract.")
    asyncio.run(saved_then_rerun(fake_langfuse, fake_openai, [run.id]))
    [experiment_id] = fake_langfuse.traces()
    with closing(connect()) as database:
        delete_session(database, session_id)

    _looks(fake_langfuse, MovableClock(datetime.now(UTC)))

    assert experiment_id in fake_langfuse.deleted
    assert fake_langfuse.datasets["renewals"] == {}


def test_experiment_trace_copies_expire_after_90_days(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    from tests.api.test_test_sets import saved_then_rerun

    fake_openai.reply(_answer("March."))
    chat(fake_openai, "When does Acme renew?")
    with closing(connect()) as database:
        [run] = runs.recent(database)
    fake_openai.reply("March, per the contract.")
    asyncio.run(saved_then_rerun(fake_langfuse, fake_openai, [run.id]))
    [experiment_id] = fake_langfuse.traces()

    _looks(fake_langfuse, MovableClock(datetime.now(UTC) + timedelta(days=91)))

    assert experiment_id in fake_langfuse.deleted
