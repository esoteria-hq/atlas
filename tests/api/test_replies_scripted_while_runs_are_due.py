"""A reply a test scripts goes to the work the test starts next, never to a run already due to call
the model: such a run, woken late on a busy machine (a card's chat carrying on, a request owed its
Subagents' reports, a background command's news, a round still writing its note), took the reply
and left the test's own request with the wrong one (docs/flaky-tests.md, 2026-11-08)."""

import asyncio
import json
import sqlite3
import threading
from collections.abc import Callable
from contextlib import closing

import httpx2
import pytest

from atlas.api import engine_work, routine_monitoring
from atlas.store import routines, tasks
from atlas.store.db import connect, transaction
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Json, Rpc
from tests.api.tool_runs import run_tool
from tests.fakes import runs_due
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.runs_due import Settle
from tests.waits import HANG_GUARD, until


def late_until_scripted(
    monkeypatch: pytest.MonkeyPatch, fake: FakeOpenAI, when: Callable[[Json], bool]
) -> threading.Event:
    """Hold each request `when` accepts until the test starts scripting a reply: a run woken
    late, calling the model just as the test scripts for its next one. The event is set once
    such a request has come."""
    scripting, came = threading.Event(), threading.Event()
    reply, handle = fake.reply, fake.handle_async_request

    def scripted(*parts: object, **options: object) -> None:
        scripting.set()
        reply(*parts, **options)  # pyright: ignore[reportArgumentType] - passed on as given

    async def late(request: httpx2.Request) -> httpx2.Response:
        if when(json.loads(await request.aread())):
            came.set()
            await asyncio.to_thread(scripting.wait, HANG_GUARD)
        return await handle(request)

    monkeypatch.setattr(fake, "reply", scripted)
    monkeypatch.setattr(fake, "handle_async_request", late)
    return came


def _reviews_the_pipeline(body: Json) -> bool:
    return "Review the pipeline" in str(body["input"])


def _saved_routine(rpc: Rpc, name: str, instruction: str) -> str:
    return rpc.call(
        "routine.save",
        {
            "name": name,
            "instruction": instruction,
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
        },
    )["routine"]["id"]


def _started_routine(rpc: Rpc) -> None:
    routine = _saved_routine(rpc, "Pipeline", "Review the pipeline")
    rpc.call("routine.run", {"routine_id": routine})


def _routine_of(database: sqlite3.Connection, task_id: str) -> str | None:
    row = database.execute(
        "SELECT routine_id FROM routine_runs WHERE task_id=?", (task_id,)
    ).fetchone()
    return row[0] if row else None


def _chat(rpc: Rpc, text: str) -> str:
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, text)
    return str(events[-1]["payload"]["text"])


def test_a_reply_scripted_while_a_run_is_due_goes_to_the_request_the_test_makes_next(
    monkeypatch: pytest.MonkeyPatch, fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    came = late_until_scripted(monkeypatch, fake_openai, _reviews_the_pipeline)
    _started_routine(rpc)
    assert came.wait(HANG_GUARD)

    fake_openai.reply("Acme renews on Friday.")

    assert _chat(rpc, "When does Acme renew?") == "Acme renews on Friday."


def test_a_run_the_test_holds_takes_the_reply_scripted_for_its_next_call(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    hold = Hold()
    remember = {"action": "write", "section": "Facts", "fact": "Acme renews on Friday."}
    fake_openai.reply(hold, ToolCall("UpdateMemory", remember))
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Remember Acme renews on Friday."})
    hold.wait_reached()

    # The held run is the test's own: scripting meanwhile doesn't wait for it to end.
    fake_openai.reply("Noted: Acme renews on Friday.")
    hold.release()

    events = rpc.events_until_complete(session_id=session)
    assert events[-1]["payload"]["text"] == "Noted: Acme renews on Friday."


def test_the_settle_sees_the_engine_make_its_passes_and_read_its_commands(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # The settle hooks the engine's own steps; renamed or moved, it would wait for nothing.
    settle = fake_openai.settle
    assert isinstance(settle, Settle)
    fake_openai.reply("Acme renews on Friday.")

    assert _chat(rpc, "When does Acme renew?") == "Acme renews on Friday."
    engine = settle.engine
    until(lambda: engine.follows_ended)
    assert engine.loops == 1
    assert engine.ended > 0
    assert engine.owner is not None


def behind(
    monkeypatch: pytest.MonkeyPatch,
    fake: FakeOpenAI,
    first: Callable[[Json], bool],
    then: Callable[[Json], bool],
) -> None:
    """Hold each request `then` accepts until a request `first` accepts has come: the test's own
    request, on a busy machine, arriving after a run woken late."""
    came = threading.Event()
    handle = fake.handle_async_request

    async def ordered(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(await request.aread())
        if first(body):
            came.set()
        elif then(body):
            await asyncio.to_thread(came.wait, HANG_GUARD)
        return await handle(request)

    monkeypatch.setattr(fake, "handle_async_request", ordered)


def _tells_command_news(body: Json) -> bool:
    return "A background command you started has news" in json.dumps(body["input"])


def _asks_when_acme_renews(body: Json) -> bool:
    return "When does Acme renew?" in json.dumps(body["input"])


@pytest.mark.usefixtures("streaming_chat")
def test_a_reply_scripted_as_a_background_command_ends_goes_to_the_request_the_test_makes_next(
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    name_cloud_computer()
    fake_cloud_computer.background_command("make build", output="compiling\n")
    run_tool(fake_openai, rpc, "Shell", {"command": "make build", "block_until_ms": 2000})
    behind(monkeypatch, fake_openai, _tells_command_news, _asks_when_acme_renews)
    # The run that started it is told once the engine reads the end: just after the test scripts.
    fake_cloud_computer.end_command("make build", exit_code=0, output="compiling\nbuilt\n")

    fake_openai.reply("Acme renews on Friday.")

    assert _chat(rpc, "When does Acme renew?") == "Acme renews on Friday."


def _held_reading_its_source(monkeypatch: pytest.MonkeyPatch, routine: str) -> Hold:
    """The routine's run reads a source before it starts, and that reading waits at the hold:
    a fake's hold reached while the engine prepares a task, outside any run."""
    reading = Hold()
    has_source, prepare = routine_monitoring.has_source, routine_monitoring.prepare

    def watching(database: sqlite3.Connection, task: tasks.Task) -> bool:
        return _routine_of(database, task.id) == routine or has_source(database, task)

    async def read(database: sqlite3.Connection, task: tasks.Task, *more: object) -> bool:
        if _routine_of(database, task.id) != routine:
            return await prepare(database, task, *more)  # pyright: ignore[reportArgumentType] - passed on as given
        await reading.reach()
        return False

    monkeypatch.setattr(routine_monitoring, "has_source", watching)
    monkeypatch.setattr(routine_monitoring, "prepare", read)
    return reading


def _ready_until_passes_after_scripting(
    monkeypatch: pytest.MonkeyPatch, fake: FakeOpenAI, routine: str, passes: int
) -> None:
    """The routine's run sits ready until `passes` engine passes after the test starts scripting
    a reply, then starts: work queued just as the test scripts, on a busy machine."""
    scripting = threading.Event()
    looked = 0
    reply, too_soon = fake.reply, routines.too_soon

    def scripted(*parts: object, **options: object) -> None:
        scripting.set()
        reply(*parts, **options)  # pyright: ignore[reportArgumentType] - passed on as given

    def waits(database: sqlite3.Connection, task_id: str, now: float) -> bool:
        nonlocal looked
        if _routine_of(database, task_id) != routine:
            return too_soon(database, task_id, now)
        looked += scripting.is_set()
        return looked <= passes

    monkeypatch.setattr(fake, "reply", scripted)
    monkeypatch.setattr(routines, "too_soon", waits)


def test_a_hold_reached_preparing_one_task_leaves_another_sessions_ready_work_due(
    monkeypatch: pytest.MonkeyPatch, fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    watched = _saved_routine(rpc, "Watch", "Watch the forecast")
    reading = _held_reading_its_source(monkeypatch, watched)
    rpc.call("routine.run", {"routine_id": watched})
    reading.wait_reached()
    pipeline = _saved_routine(rpc, "Pipeline", "Review the pipeline")
    _ready_until_passes_after_scripting(monkeypatch, fake_openai, pipeline, passes=3)
    behind(monkeypatch, fake_openai, _reviews_the_pipeline, _asks_when_acme_renews)
    rpc.call("routine.run", {"routine_id": pipeline})

    # The held reading is the test's; the pipeline's run, ready in its own session, is due.
    fake_openai.reply("Acme renews on Friday.")

    assert _chat(rpc, "When does Acme renew?") == "Acme renews on Friday."
    reading.release()


def test_a_reply_scripted_just_after_the_test_makes_a_run_due_waits_for_it(
    monkeypatch: pytest.MonkeyPatch, fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    settle = fake_openai.settle
    assert isinstance(settle, Settle)
    until(lambda: settle.engine.ended)
    # Passes long enough that what the test does next lands within one.
    monkeypatch.setattr(engine_work, "PASS_EVERY", 1.0)
    fake_openai.reply("Reviewed the pipeline.")
    _started_routine(rpc)

    fake_openai.reply("Acme renews on Friday.")

    assert _chat(rpc, "When does Acme renew?") == "Acme renews on Friday."


def test_a_reply_scripted_inside_the_tests_own_transaction_fails_loudly(
    monkeypatch: pytest.MonkeyPatch, fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    settle = fake_openai.settle
    assert isinstance(settle, Settle)
    until(lambda: settle.engine.ended)
    _started_routine(rpc)
    monkeypatch.setattr(runs_due, "HANG_GUARD", 1.0)

    with (
        closing(connect()) as database,
        transaction(database),
        pytest.raises(AssertionError, match="the engine made no pass"),
    ):
        fake_openai.reply("Reviewed the pipeline.")
