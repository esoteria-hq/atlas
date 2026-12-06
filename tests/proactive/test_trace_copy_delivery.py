"""Copying traces after Langfuse refusals, outages and worker interruption."""

import asyncio
from contextlib import closing
from datetime import timedelta

import pytest

from atlas import paths
from atlas.harness.openai_transport import ModelRequest, OpenAITransport
from atlas.store import jobs, runs, trace_outbox, traces
from atlas.store.db import connect
from atlas.store.sessions import Message
from tests.fakes.clock import MovableClock
from tests.fakes.fake_langfuse import FakeLangfuse
from tests.fakes.fake_openai import FakeOpenAI
from tests.proactive.trace_copy_cases import START
from tests.proactive.trace_copy_cases import answer as _answer
from tests.proactive.trace_copy_cases import fake_langfuse as fake_langfuse
from tests.proactive.trace_copy_cases import looks as _looks
from tests.trace_command_cases import chat


def test_while_langfuse_is_down_traces_wait_then_arrive_in_order(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    fake_openai.reply(_answer("March."))
    fake_openai.reply(_answer("April."))
    chat(fake_openai, "When does Acme renew?", "And Globex?")
    with closing(connect()) as database:
        second, first = runs.recent(database)
    clock = MovableClock(START)
    fake_langfuse.down = True

    _looks(fake_langfuse, clock)

    with closing(connect()) as database:
        assert trace_outbox.backlog(database)[0] == 2
    fake_langfuse.down = False
    clock.now = START + timedelta(minutes=2)
    _looks(fake_langfuse, clock)
    assert list(fake_langfuse.traces()) == [first.id, second.id]


def test_with_no_langfuse_configured_nothing_is_sent_and_nothing_fails(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    paths.config_file().write_text("profile: dana\n")
    fake_openai.reply(_answer("March."))
    chat(fake_openai, "When does Acme renew?")

    _looks(fake_langfuse, MovableClock(START))

    assert fake_langfuse.exports == []
    with closing(connect()) as database:
        assert trace_outbox.backlog(database)[0] == 1


def test_a_trace_langfuse_refuses_outright_is_set_aside_and_holds_up_none_behind_it(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    fake_openai.reply(_answer("March."))
    fake_openai.reply(_answer("April."))
    chat(fake_openai, "When does Acme renew?", "And Globex?")
    with closing(connect()) as database:
        second, first = runs.recent(database)
    fake_langfuse.refuse_next = 1

    _looks(fake_langfuse, MovableClock(START))

    assert list(fake_langfuse.traces()) == [second.id]
    with closing(connect()) as database:
        health = trace_outbox.health(database)
        assert (health.waiting, health.refused) == (0, 1)
        [refused] = trace_outbox.refused(database)
    assert refused.run_id == first.id and "a span attribute is too large" in refused.error

    with closing(connect()) as database:
        assert trace_outbox.retry(database, now=START.timestamp()) == 1
    _looks(fake_langfuse, MovableClock(START))
    assert list(fake_langfuse.traces()) == [second.id, first.id]
    with closing(connect()) as database:
        assert trace_outbox.health(database).refused == 0


def test_a_refused_item_an_admin_discards_is_gone(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    fake_openai.reply(_answer("March."))
    chat(fake_openai, "When does Acme renew?")
    fake_langfuse.refuse_next = 1
    _looks(fake_langfuse, MovableClock(START))
    with closing(connect()) as database:
        [refused] = trace_outbox.refused(database)

        assert trace_outbox.discard(database, refused.id) == 1

        assert trace_outbox.health(database).refused == 0
        assert trace_outbox.retry(database, now=START.timestamp()) == 0


def test_a_wrong_address_keeps_traces_waiting_until_it_is_fixed(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    fake_openai.reply(_answer("March."))
    chat(fake_openai, "When does Acme renew?")
    clock = MovableClock(START)
    fake_langfuse.answer_next = [404]

    _looks(fake_langfuse, clock)

    with closing(connect()) as database:
        health = trace_outbox.health(database)
        assert (health.waiting, health.refused) == (1, 0)
    clock.now = START + timedelta(minutes=2)
    _looks(fake_langfuse, clock)
    assert len(fake_langfuse.traces()) == 1


def test_a_run_too_large_for_one_request_waits_and_is_said_to_be_too_large(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    fake_openai.reply(_answer("March."))
    chat(fake_openai, "When does Acme renew?")
    clock = MovableClock(START)
    fake_langfuse.answer_next = [413]

    _looks(fake_langfuse, clock)

    with closing(connect()) as database:
        health = trace_outbox.health(database)
    assert (health.waiting, health.too_large, health.refused) == (1, 1, 0)
    clock.now = START + timedelta(minutes=2)
    _looks(fake_langfuse, clock)
    assert len(fake_langfuse.traces()) == 1


def test_wrong_keys_keep_traces_waiting(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-wrong")
    fake_openai.reply(_answer("March."))
    chat(fake_openai, "When does Acme renew?")

    _looks(fake_langfuse, MovableClock(START))

    assert fake_langfuse.unauthorized == 1 and fake_langfuse.exports == []
    with closing(connect()) as database:
        assert trace_outbox.backlog(database)[0] == 1


def test_a_trace_that_cannot_be_built_waits_and_holds_up_none_behind_it(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    fake_openai.reply(_answer("March."))
    fake_openai.reply(_answer("April."))
    chat(fake_openai, "When does Acme renew?", "And Globex?")
    with closing(connect()) as database:
        second, first = runs.recent(database)
        # What only a fault of Atlas's own leaves: a recorded call nothing can read back.
        kept = dict(
            database.execute("SELECT id, request FROM trace_calls WHERE run_id = ?", (first.id,))
        )
        database.execute(
            "UPDATE trace_calls SET request = 'not JSON' WHERE run_id = ?", (first.id,)
        )
        database.commit()
    clock = MovableClock(START)

    _looks(fake_langfuse, clock)

    assert list(fake_langfuse.traces()) == [second.id]
    with closing(connect()) as database:
        health = trace_outbox.health(database)
        assert (health.waiting, health.refused) == (1, 0)
        for call_id, request in kept.items():
            database.execute("UPDATE trace_calls SET request = ? WHERE id = ?", (request, call_id))
        database.commit()
    # It waits for its own retry like any failure: not tried again at the very next look.
    _looks(fake_langfuse, clock)
    assert list(fake_langfuse.traces()) == [second.id]
    clock.now = START + timedelta(minutes=2)
    _looks(fake_langfuse, clock)
    assert list(fake_langfuse.traces()) == [second.id, first.id]


def test_an_answer_that_is_not_langfuses_keeps_traces_waiting(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    fake_openai.reply(_answer("March."))
    chat(fake_openai, "When does Acme renew?")
    clock = MovableClock(START)
    # Some other web server at the address: a page, answered 200. Langfuse always answers JSON.
    fake_langfuse.answer_next = [200]

    _looks(fake_langfuse, clock)

    with closing(connect()) as database:
        health = trace_outbox.health(database)
    assert (health.waiting, health.refused, health.maybe_missing) == (1, 0, 0)
    # It waits its turn like Langfuse being away: the very next look doesn't try again.
    _looks(fake_langfuse, clock)
    assert fake_langfuse.traces() == {}
    clock.now = START + timedelta(minutes=2)
    _looks(fake_langfuse, clock)
    assert len(fake_langfuse.traces()) == 1


def test_a_job_run_its_worker_was_killed_during_still_reaches_langfuse_once(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    fake_openai.reply("Read.")
    clock = MovableClock(START)

    async def killed_during() -> int:
        with closing(connect()) as database:
            now = START.timestamp()
            jobs.add_job(database, "reading", "reading", every_seconds=3600, next_run_at=now)
            claim = jobs.claim_due_job(database, now=now, leases={"reading": 60})
            assert claim is not None
            token = runs.job.set(runs.InJob(database, claim.run_id, claim.job_id))
            try:
                await OpenAITransport(
                    fake_openai.client(), model="gpt-6-luna", profile="dana"
                ).reply(
                    ModelRequest(
                        "Read this.",
                        [Message("user", "The mail")],
                        "low",
                        100,
                        cache_scope="reading",
                    )
                )
            finally:
                runs.job.reset(token)
            # The worker dies here: the run is never recorded as ended, nor queued. The next
            # worker takes the job once its lease is up, which ends the run it finds going.
            later = now + 3600
            assert jobs.claim_due_job(database, now=later, leases={"reading": 60}) is not None
            return claim.run_id

    job_run_id = asyncio.run(killed_during())
    clock.now = START + timedelta(hours=1)

    _looks(fake_langfuse, clock)

    assert list(fake_langfuse.traces()) == [traces.job_trace_id("dana", job_run_id)]
    # The next worker to start finds it copied and sends nothing again.
    _looks(fake_langfuse, clock)
    assert len(fake_langfuse.exports) == 1
