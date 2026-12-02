"""While Atlas's AI model can't be called for anyone (its key missing or refused, its account out
of credit), work waits instead of failing: no stuck card or notice per run, one problem for the
health line, and every held run goes on by itself once the model works again (live 2026-10-25:
a missing key made a stuck card of each of ~1,450 runs)."""

import json
import time
from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import trace_view
from atlas.store import model_holds, runs
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD

type Json = dict[str, Any]


@pytest.fixture
def linear_clock(clock: MovableClock) -> MovableClock:
    """The engine runs on the tests' movable clock, so a minute of it goes by at once: on the
    wall clock, held work waited a real minute to try the model again."""
    return clock


def held(rpc: Rpc, session: str | None = None) -> list[Json]:
    """The tasks waiting for the model, once there are any."""
    deadline = time.monotonic() + HANG_GUARD
    while True:
        found = [
            task
            for task in rpc.call("task.list", {"session_id": session} if session else {})["tasks"]
            if task["wait_reason"] == "model"
        ]
        if found:
            return found
        assert time.monotonic() < deadline, json.dumps(rpc.call("task.list"))
        time.sleep(0.02)


def kept_cause() -> str | None:
    """Why the model can't be called in the server's words, kept beside the user's words for
    Esoteria's Slack (`atlas.builder`)."""
    with closing(connect()) as database:
        found = model_holds.problem(database)
    return found.cause if found else None


def until(done: Any, what: str) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not done():
        assert time.monotonic() < deadline, what
        time.sleep(0.02)


def reported(rpc: Rpc) -> str | None:
    """What the user's health line says (`model.health`)."""
    return rpc.call("model.health")["problem"]


def held_count(rpc: Rpc, count: int) -> None:
    until(lambda: len(held(rpc)) >= count, json.dumps(rpc.call("task.list")))


def wake_up(browser: TestClient, clock: MovableClock, issue: str) -> None:
    """A Linear issue changed: a Wake-up nobody asked for starts on it."""
    event = json.loads(body(when=clock.now.timestamp()))
    event["data"]["id"] = issue
    assert post(browser, json.dumps(event).encode(), delivery=issue).status_code == 200


ISSUES = [f"2222222{n}-2222-4222-8222-222222222222" for n in range(3)]


def test_event_work_while_the_model_is_out_of_credit_waits_with_no_card_or_notice(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    ambient(rpc, browser)
    fake_openai.fail(402, message="Insufficient Balance")

    assert post(browser, body(when=clock.now.timestamp())).status_code == 200
    [task] = held(rpc)

    assert task["status"] == "waiting"
    cards = rpc.call("execution.list")["cards"]
    assert [card for card in cards if card["stuck_reason"] or card["needs_you"]] == []
    assert rpc.call("notification.claim", {"device_id": "mac"})["notifications"] == []


def test_background_work_meeting_it_tells_the_user_only_once_the_model_failed_a_minute_on(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    ambient(rpc, browser)
    for seen, issue in enumerate(ISSUES, start=1):
        fake_openai.fail(402, message="Insufficient Balance")
        wake_up(browser, clock, issue)
        held_count(rpc, seen)
        # Esoteria's Slack reads the cause from the first sighting; the user's line waits.
        assert "out of credit" in (kept_cause() or "")
        assert reported(rpc) is None, f"sighting {seen}, {seen * 20 - 20} s after the first"
        clock.now += timedelta(seconds=20)

    fake_openai.fail(402, message="Insufficient Balance")
    clock.now += timedelta(seconds=model_holds.TRY_EVERY)

    until(lambda: reported(rpc) is not None, "the retry failing a minute on tells the user")
    assert "out of credit" in (reported(rpc) or "")


def test_the_users_chat_meeting_it_tells_them_at_once_even_while_background_work_waits(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    ambient(rpc, browser)
    fake_openai.fail(402, message="Insufficient Balance")
    wake_up(browser, clock, ISSUES[0])
    held_count(rpc, 1)
    assert reported(rpc) is None

    clock.now += timedelta(seconds=10)
    fake_openai.fail(402, message="Insufficient Balance")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research Acme")

    assert "out of credit" in (reported(rpc) or "")


def test_a_problem_the_model_working_cleared_starts_again_untold(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    ambient(rpc, browser)
    fake_openai.fail(402, message="Insufficient Balance")
    wake_up(browser, clock, ISSUES[0])
    held_count(rpc, 1)

    fake_openai.reply("Nothing to do on this issue.")
    clock.now += timedelta(seconds=model_holds.TRY_EVERY + 1)
    until(lambda: kept_cause() is None, "the retry working clears the problem")
    until(lambda: not held_now(rpc), json.dumps(rpc.call("task.list")))

    fake_openai.fail(402, message="Insufficient Balance")
    wake_up(browser, clock, ISSUES[1])
    held_count(rpc, 1)
    assert "out of credit" in (kept_cause() or "")
    assert reported(rpc) is None


def held_now(rpc: Rpc) -> list[Json]:
    return [task for task in rpc.call("task.list")["tasks"] if task["wait_reason"] == "model"]


def test_held_work_goes_on_by_itself_once_the_model_works_again(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    fake_openai.fail(402, message="Insufficient Balance")
    fake_openai.fail(402, message="Insufficient Balance")
    first, second = (rpc.call("session.create")["session_id"] for _ in range(2))
    # Each reply says it is held, so the chat says it will answer later rather than that it failed.
    for session, words in ((first, "Research Acme"), (second, "Research Globex")):
        done = rpc.submit(session, words)[-1]["payload"]
        assert (done["status"], done["reason"], done["held"]) == ("error", "model_off", True)
    held(rpc, first)
    held(rpc, second)

    fake_openai.reply("Acme is a manufacturer in Ohio.")
    fake_openai.reply("Globex is a utility in Oregon.")
    clock.now += timedelta(seconds=61)
    later = rpc.events_until_complete()[-1]["payload"]
    assert (later["status"], later["held"]) == ("complete", False)

    until(
        lambda: all(
            task["status"] == "completed"
            for session in (first, second)
            for task in rpc.call("task.list", {"session_id": session})["tasks"]
        ),
        json.dumps(rpc.call("task.list")),
    )
    assert len(fake_openai.requests) == 4
    assert rpc.call("model.health")["problem"] is None


def test_held_work_waits_for_its_turn_to_try_the_model_again(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    fake_openai.fail(402, message="Insufficient Balance")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research Acme")
    held(rpc, session)

    clock.now += timedelta(seconds=30)
    time.sleep(0.5)

    assert len(fake_openai.requests) == 1
    assert held(rpc, session)[0]["status"] == "waiting"


def test_on_atlass_plan_without_its_key_work_waits_and_only_the_server_names_the_key(
    monkeypatch: Any, caplog: pytest.LogCaptureFixture
) -> None:
    from atlas.api.app import create_app
    from tests.api.rep_client import rep_client

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    on_atlass_plan = {"x-atlas-plan": "atlas-key"}

    with (
        rep_client(create_app()) as engine,
        engine.websocket_connect("/ws", headers=on_atlass_plan) as socket,
    ):
        rpc = Rpc(socket)
        session = rpc.call("session.create")["session_id"]
        done = rpc.submit(session, "Hi")[-1]["payload"]

        assert done["status"] == "error"
        assert held(rpc, session)[0]["status"] == "waiting"
        # The user reads plain words; which key is missing is the server's log's (developer,
        # 2026-11-04: "these things shouldn't be shown to the user").
        problem = rpc.call("model.health")["problem"] or ""
        assert problem == (
            "Atlas's model isn't set up on its server yet. "
            "That's on our side, not something you did."
        )
        assert "OPENAI_API_KEY" not in problem
        assert "OPENAI_API_KEY" in caplog.text
        assert kept_cause() == "OpenAI's key OPENAI_API_KEY is missing on the server"


def test_a_refused_key_holds_the_work_in_plain_words_and_only_the_server_names_the_key(
    fake_openai: FakeOpenAI, rpc: Rpc, caplog: pytest.LogCaptureFixture
) -> None:
    fake_openai.fail(401, message="Incorrect API key provided: sk-proj-abc123.")
    session = rpc.call("session.create")["session_id"]

    done = rpc.submit(session, "Research Acme")[-1]["payload"]

    assert "sk-proj-abc123" not in done["error"]
    assert held(rpc, session)[0]["status"] == "waiting"
    problem = rpc.call("model.health")["problem"] or ""
    assert problem == (
        "Atlas's server couldn't sign in to its model. That's on our side, not something you did."
    )
    assert "OPENAI_API_KEY" not in problem
    assert "OPENAI_API_KEY" in caplog.text
    assert kept_cause() == "OpenAI refused the server's key OPENAI_API_KEY"


def outcomes(task_id: str) -> list[str]:
    """How each of the task's runs reads on the Admin's run line (`atlas trace list`), oldest
    first."""
    with closing(connect()) as database:
        return [
            trace_view.came_to(run, run.ending or "running")
            for run in runs.of_task(database, task_id)
        ]


def test_held_work_reads_still_waiting_only_until_it_goes_on(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    """Live 2026-11-27: an hour of DeepSeek out of credit left a run a minute per profile reading
    "still waiting: model" (176 of them), though every held task went on once it was topped up.
    Each minute's try is a run of its own, and its outcome was decided once, as it ended."""
    ambient(rpc, browser)
    for issue in ISSUES[:2]:
        fake_openai.fail(402, message="Insufficient Balance")
        wake_up(browser, clock, issue)
    held_count(rpc, 2)
    for minute in range(3):
        tried = len(fake_openai.requests)
        fake_openai.fail(402, message="Insufficient Balance")
        clock.now += timedelta(seconds=model_holds.TRY_EVERY + 1)
        until(lambda tried=tried: len(fake_openai.requests) > tried, f"try {minute + 1}")
        held_count(rpc, 2)

    still = "still waiting: model"
    for task in held(rpc):
        *earlier, newest = outcomes(task["id"])
        assert still in newest
        assert earlier and not any(still in line for line in earlier), earlier

    for _ in ISSUES[:2]:
        fake_openai.reply("Nothing to do on this issue.")
    clock.now += timedelta(seconds=model_holds.TRY_EVERY + 1)
    until(
        lambda: all(task["status"] == "completed" for task in rpc.call("task.list")["tasks"]),
        json.dumps(rpc.call("task.list")),
    )
    lines = [line for task in rpc.call("task.list")["tasks"] for line in outcomes(task["id"])]
    assert len(lines) == 2 + 3 + 2
    assert not any(still in line for line in lines), lines
