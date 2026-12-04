"""A coding job's model calls through the model relay reach the user's Langfuse as one trace of
their own: named for the coding job, the profile as its user, the launching chat as its session,
the job and the run that launched it in its metadata; calls made later join that trace, and no
span Langfuse accepted is ever sent again."""

import asyncio
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config, paths
from atlas.integrations.providers import Providers
from atlas.proactive import trace_copy
from atlas.proactive.worker import Worker
from atlas.store import coding_job_tokens, coding_jobs, runs, tasks, traces
from atlas.store.db import connect
from atlas.store.sessions import Message, add_message, create_session, delete_session
from atlas.store.usage import Usage
from tests.fakes.clock import MovableClock
from tests.fakes.fake_langfuse import ADDRESS, PUBLIC_KEY, SECRET_KEY, FakeLangfuse
from tests.fakes.fake_openai import FakeOpenAI

type Json = dict[str, Any]


@pytest.fixture
def fake_langfuse(monkeypatch: pytest.MonkeyPatch) -> FakeLangfuse:
    """Langfuse configured for the profile, before the engine starts."""
    settings = paths.config_file()
    kept = settings.read_text() if settings.exists() else ""
    settings.write_text(f"{kept}\nlangfuse:\n  address: {ADDRESS}\n")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", PUBLIC_KEY)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", SECRET_KEY)
    return FakeLangfuse()


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def launched(database: sqlite3.Connection, clock: MovableClock) -> tuple[str, str, str]:
    """A chat whose run launched coding job `job-7`; (session, task, launching run)."""
    now = clock().timestamp()
    create_session(database, "chat-7", source="chat", model="gpt-6-luna", now=now)
    message_id = add_message(database, "chat-7", Message("user", "Fix the login bug"), now=now)
    task = tasks.begin(
        database,
        session_id="chat-7",
        message_id=message_id,
        instruction="Fix the login bug",
        trigger="chat",
        toolset="chat",
        owner="test",
        now=now,
    )
    running = runs.begin(
        database,
        session_id="chat-7",
        task_id=task.id,
        trigger="chat",
        toolset="chat",
        surface=None,
        prompt_version=None,
        model="gpt-6-luna",
        now=now,
    )
    token = runs.current.set(running)
    try:
        traces.tool_called(
            database,
            call_id="call-launch",
            name="StartCodingJob",
            arguments="{}",
            output='{"job_id": "job-7"}',
            ok=True,
            summary="Started",
            started_at=now,
            now=now,
        )
    finally:
        runs.current.reset(token)
    # The launching turn is over: the engine has nothing of the chat's to run.
    tasks.finish(database, task, "completed", now=now)
    coding_jobs.started(
        database,
        coding_jobs.Job(
            job_id="job-7",
            task_id=task.id,
            agent="atlas",
            place="cloud_computer",
            repo="acme/app",
            title="Fix the login bug",
            work_branch=None,
            started_at=now,
            result=None,
            tool_call_id="call-launch",
        ),
        give_up_at=now + 3600,
    )
    return "chat-7", task.id, running.id


def _relay(browser: TestClient, token: str, said: str) -> None:
    answer = browser.post(
        f"/model-relay/{config.profile_name()}/v1/responses",
        json={"model": "coding", "input": [{"role": "user", "content": said}], "stream": True},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert answer.status_code == 200, answer.text


def _looks(fake_langfuse: FakeLangfuse, clock: MovableClock) -> None:
    """One look of the worker, which copies what waits for Langfuse once its jobs are done."""
    copy = trace_copy.copier(http=fake_langfuse.client)
    with closing(connect()) as database:
        asyncio.run(Worker(database, Providers(), clock, kinds={}, after_look=[copy]).look())


def _attributes(span: Json) -> Json:
    return {each["key"]: next(iter(each["value"].values())) for each in span["attributes"]}


def test_a_coding_jobs_calls_arrive_as_one_trace_naming_the_user_and_the_launching_run(
    fake_langfuse: FakeLangfuse,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    database: sqlite3.Connection,
    clock: MovableClock,
) -> None:
    session_id, task_id, run_id = launched(database, clock)
    token = coding_job_tokens.mint(
        database, job_id="job-7", task_id=task_id, now=clock().timestamp()
    )
    fake_openai.reply("Reading app.py.")
    fake_openai.reply("Fixed.")
    _relay(browser, token, "Find the login bug")
    _relay(browser, token, "Fix it")

    _looks(fake_langfuse, clock)

    [(_, spans)] = fake_langfuse.traces().items()
    every = [_attributes(span) for span in spans]
    assert {(said["langfuse.user.id"], said["langfuse.session.id"]) for said in every} == {
        (config.profile_name(), session_id)
    }
    assert {said["langfuse.trace.name"] for said in every} == {"coding job: Fix the login bug"}
    root, *calls = spans
    metadata = {
        key.removeprefix("langfuse.trace.metadata."): value
        for key, value in _attributes(root).items()
        if key.startswith("langfuse.trace.metadata.")
    }
    assert metadata["coding_job_id"] == "job-7"
    assert metadata["task_id"] == task_id
    assert metadata["launched_by_run_id"] == run_id
    assert "parentSpanId" not in root
    assert [_attributes(span)["langfuse.observation.type"] for span in calls] == [
        "generation",
        "generation",
    ]
    assert {span["parentSpanId"] for span in calls} == {root["spanId"]}
    assert "Find the login bug" in _attributes(calls[0])["langfuse.observation.input"]


def test_a_coding_jobs_later_calls_join_its_trace_and_nothing_is_sent_twice(
    fake_langfuse: FakeLangfuse,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    database: sqlite3.Connection,
    clock: MovableClock,
) -> None:
    _, task_id, _ = launched(database, clock)
    token = coding_job_tokens.mint(
        database, job_id="job-7", task_id=task_id, now=clock().timestamp()
    )
    fake_openai.reply("Reading app.py.")
    _relay(browser, token, "Find the login bug")
    _looks(fake_langfuse, clock)
    # Langfuse is away for the next copy: the new call waits, and goes alone once it is back.
    fake_openai.reply("Fixed.")
    _relay(browser, token, "Fix it")
    fake_langfuse.down = True
    _looks(fake_langfuse, clock)
    fake_langfuse.down = False
    clock.now += timedelta(minutes=5)
    _looks(fake_langfuse, clock)
    _looks(fake_langfuse, clock)

    [(trace_id, spans)] = fake_langfuse.traces().items()
    assert len(fake_langfuse.exports) == 2
    ids = [span["spanId"] for span in spans]
    assert len(ids) == len(set(ids)) == 3
    first, second = (
        [span["name"] for span in export["resourceSpans"][0]["scopeSpans"][0]["spans"]]
        for export in fake_langfuse.exports
    )
    assert first == ["coding job: Fix the login bug", "coding_job"]
    assert second == ["coding_job"]
    assert "Fix it" in json.dumps(spans[-1])
    assert (
        trace_id
        == fake_langfuse.exports[1]["resourceSpans"][0]["scopeSpans"][0]["spans"][0]["traceId"]
    )


def test_deleting_the_chat_that_launched_a_coding_job_deletes_its_calls_here_and_there(
    fake_langfuse: FakeLangfuse,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    database: sqlite3.Connection,
    clock: MovableClock,
) -> None:
    session_id, task_id, _ = launched(database, clock)
    token = coding_job_tokens.mint(
        database, job_id="job-7", task_id=task_id, now=clock().timestamp()
    )
    fake_openai.reply("Reading app.py.")
    _relay(browser, token, "Find the login bug")
    _looks(fake_langfuse, clock)
    [trace_id] = fake_langfuse.traces()
    # A call made since, not yet copied, must never be.
    fake_openai.reply("Fixed.")
    _relay(browser, token, "Fix it")

    delete_session(database, session_id)
    clock.now += timedelta(minutes=5)
    _looks(fake_langfuse, clock)
    _looks(fake_langfuse, clock)

    assert traces.coding_job_calls(database, "job-7") == []
    assert traces.side_calls(database) == []
    assert len(fake_langfuse.exports) == 1
    assert trace_id in fake_langfuse.deleted
    assert "Fix it" not in json.dumps(fake_langfuse.exports)
    (texts,) = database.execute(
        "SELECT count(*) FROM trace_texts WHERE text LIKE '%login bug%'"
    ).fetchone()
    assert texts == 0


def test_a_subagents_coding_job_goes_with_the_chat_that_launched_the_subagent(
    fake_langfuse: FakeLangfuse, database: sqlite3.Connection, clock: MovableClock
) -> None:
    session_id, task_id, _ = launched(database, clock)
    now = clock().timestamp()
    create_session(database, "subagent-7", source="chat", model="gpt-6-luna", now=now)
    message_id = add_message(database, "subagent-7", Message("user", "Fix the tests"), now=now)
    subagent = tasks.begin(
        database,
        session_id="subagent-7",
        message_id=message_id,
        instruction="Fix the tests",
        trigger="chat",
        toolset="chat",
        owner="test",
        now=now,
        parent_id=task_id,
    )
    coding_jobs.started(
        database,
        coding_jobs.Job(
            job_id="job-8",
            task_id=subagent.id,
            agent="atlas",
            place="cloud_computer",
            repo="acme/app",
            title="Fix the tests",
            work_branch=None,
            started_at=now,
            result=None,
            tool_call_id="call-sub",
        ),
        give_up_at=now + 3600,
    )
    begun = traces.begin(
        database,
        {"input": [{"role": "user", "content": "Run the tests"}]},
        model="gpt-6-luna",
        now=now,
        coding_job_id="job-8",
    )
    traces.ended(
        begun,
        status="answered",
        output=traces.Output("All pass."),
        usage=Usage(),
        first_token_at=None,
        now=now + 1,
    )

    delete_session(database, session_id)
    clock.now += timedelta(minutes=5)
    _looks(fake_langfuse, clock)

    assert traces.coding_job_calls(database, "job-8") == []
    assert fake_langfuse.exports == []
