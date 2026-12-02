"""A copy whose answer was lost is never sent again: Langfuse files a span sent twice as two, so a
run's, a job's, a coding job's, a side call's or a card press's export that Langfuse may have taken
counts as sent, and is counted as possibly missing (`atlas trace size`, the run metrics). A
deletion, an expiry or a score is the same however often it goes, so it is sent again."""

import asyncio
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from atlas import paths
from atlas.harness.openai_transport import ModelRequest, OpenAITransport
from atlas.integrations.providers import Providers
from atlas.proactive import run_metrics, trace_copy
from atlas.proactive.worker import Worker
from atlas.store import jobs, runs, trace_outbox, traces
from atlas.store.db import connect
from atlas.store.sessions import Message, delete_session
from atlas.store.usage import Usage
from tests.fakes.clock import MovableClock
from tests.fakes.fake_langfuse import ADDRESS, PUBLIC_KEY, SECRET_KEY, FakeLangfuse
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.proactive.test_card_press_copy import ended_run, pressed
from tests.proactive.test_side_call_copy import side_call
from tests.trace_command_cases import atlas, chat

type Json = dict[str, Any]

START = datetime(2026, 10, 10, 9, 0, tzinfo=UTC)


@pytest.fixture
def fake_langfuse(monkeypatch: pytest.MonkeyPatch) -> FakeLangfuse:
    paths.config_file().write_text(f"profile: dana\nlangfuse:\n  address: {ADDRESS}\n")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", PUBLIC_KEY)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", SECRET_KEY)
    return FakeLangfuse()


def _looks(fake_langfuse: FakeLangfuse, at: datetime) -> None:
    copy = trace_copy.copier(http=fake_langfuse.client)
    with closing(connect()) as database:
        asyncio.run(
            Worker(database, Providers(), MovableClock(at), kinds={}, after_look=[copy]).look()
        )


def _lost_once_then_never_again(fake_langfuse: FakeLangfuse, at: datetime) -> None:
    """A look whose one export Langfuse takes and whose answer is lost, then looks long after."""
    fake_langfuse.lose_answer_next = 1
    _looks(fake_langfuse, at)
    assert len(fake_langfuse.exports) == 1
    for later in (timedelta(minutes=5), timedelta(hours=2), timedelta(days=1)):
        _looks(fake_langfuse, at + later)
    assert len(fake_langfuse.exports) == 1
    with closing(connect()) as database:
        assert trace_outbox.backlog(database)[0] == 0
        assert trace_outbox.health(database).maybe_missing == 1


def test_a_run_whose_answer_was_lost_is_never_sent_again(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    fake_openai.reply(ToolCall("SendToUser", {"content": "March.", "end_turn": True}))
    chat(fake_openai, "When does Acme renew?")

    _lost_once_then_never_again(fake_langfuse, START)


def test_a_side_call_whose_answer_was_lost_is_never_sent_again(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    made = side_call(fake_openai)

    _lost_once_then_never_again(fake_langfuse, datetime.fromtimestamp(made, UTC))


def test_a_coding_jobs_calls_whose_answer_was_lost_are_never_sent_again(
    fake_langfuse: FakeLangfuse,
) -> None:
    with closing(connect()) as database:
        for said in ("Find the bug", "Fix it"):
            begun = traces.begin(
                database,
                {"input": [{"role": "user", "content": said}]},
                model="gpt-6-luna",
                now=START.timestamp(),
                coding_job_id="job-9",
            )
            traces.ended(
                begun,
                status="failed",
                output=traces.Output(),
                usage=Usage(),
                first_token_at=None,
                now=START.timestamp() + 1,
                error=(500, None, "the model failed"),
            )

    _lost_once_then_never_again(fake_langfuse, START)


def test_a_job_runs_calls_whose_answer_was_lost_are_never_sent_again(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    fake_openai.reply("Read.")

    async def job_run() -> None:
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
                        "Read this.", [Message("user", "The mail")], "low", 100, cache_scope="r"
                    )
                )
            finally:
                runs.job.reset(token)
            jobs.record_success(database, claim, now=now, summary={})
            trace_outbox.queue_job(database, claim.run_id, now=now)

    asyncio.run(job_run())

    _lost_once_then_never_again(fake_langfuse, START)


def test_a_card_press_whose_answer_was_lost_is_never_sent_again(
    fake_langfuse: FakeLangfuse,
) -> None:
    run_id = ended_run("chat-1", START.timestamp())
    _looks(fake_langfuse, START + timedelta(minutes=1))
    pressed(run_id, final=True, at=START.timestamp() + 70)
    fake_langfuse.exports.clear()

    _lost_once_then_never_again(fake_langfuse, START + timedelta(minutes=2))

    [step] = fake_langfuse.traces()[run_id]
    assert step["name"] == "email.send"


def test_an_expiry_whose_answer_was_lost_goes_again(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    fake_openai.reply(ToolCall("SendToUser", {"content": "March.", "end_turn": True}))
    chat(fake_openai, "When does Acme renew?")
    _looks(fake_langfuse, START)
    with closing(connect()) as database:
        [run] = runs.recent(database)
    fake_langfuse.lose_answer_next = 1

    _looks(fake_langfuse, START + timedelta(days=91))
    assert fake_langfuse.deleted == [run.id]
    _looks(fake_langfuse, START + timedelta(days=91, minutes=5))

    assert fake_langfuse.deleted == [run.id, run.id]
    with closing(connect()) as database:
        assert trace_outbox.backlog(database)[0] == 0


def test_a_deletion_whose_answer_was_lost_goes_again(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse
) -> None:
    fake_openai.reply(ToolCall("SendToUser", {"content": "March.", "end_turn": True}))
    session = chat(fake_openai, "When does Acme renew?")
    _looks(fake_langfuse, START)
    with closing(connect()) as database:
        [run] = runs.recent(database)
        delete_session(database, session)
    # A deletion first asks for the test items made from the trace: its answer is lost.
    fake_langfuse.lose_answer_next = 1

    _looks(fake_langfuse, START)
    assert fake_langfuse.deleted == []
    _looks(fake_langfuse, START + timedelta(minutes=5))

    assert fake_langfuse.deleted == [run.id]
    with closing(connect()) as database:
        assert trace_outbox.backlog(database)[0] == 0


def test_a_copy_that_may_be_missing_is_counted_where_an_admin_looks(
    fake_openai: FakeOpenAI, fake_langfuse: FakeLangfuse, isolated_home: Path
) -> None:
    fake_openai.reply(ToolCall("SendToUser", {"content": "March.", "end_turn": True}))
    chat(fake_openai, "When does Acme renew?")
    sent: list[str] = []
    publish = run_metrics.publisher(sent.append)
    fake_langfuse.lose_answer_next = 1
    copy = trace_copy.copier(http=fake_langfuse.client)
    clock = MovableClock(START)
    with closing(connect()) as database:
        worker = Worker(database, Providers(), clock, kinds={}, after_look=[copy, publish])
        asyncio.run(worker.look())
        clock.now = START + timedelta(minutes=1)
        asyncio.run(worker.look())

    assert "atlas.langfuse_maybe_missing:1|c|#profile:dana" in sent
    assert atlas(isolated_home, "trace", "size").endswith(
        "; 0 waiting for Langfuse; 1 copy in Langfuse may be missing what was sent"
        " (its answer was lost, so it was never sent again)\n"
    )
