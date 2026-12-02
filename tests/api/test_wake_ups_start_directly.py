"""A change in the user's apps that no routine owns starts its Wake-up as soon as the Decision
model lets it through, with nothing waiting for the Coordinator, and the changes on one thread
start one Wake-up at a time (docs/adr/2026-11-05-jevs-wake-starts-a-wake-up-directly.md). Linear
tells Atlas through its own webhook, which takes the same way."""

import time
from collections.abc import Callable
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store import runs
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold
from tests.fakes.fake_typesafe import FakeTypeSafe
from tests.fakes.side_calls import is_coordinator_call
from tests.waits import HANG_GUARD


@pytest.fixture
def linear_clock(clock: MovableClock) -> MovableClock:
    return clock


@pytest.fixture
def decision_model() -> FakeTypeSafe:
    return FakeTypeSafe(yes={"problem": 0.6})


@pytest.fixture
def linear_options(decision_model: FakeTypeSafe) -> dict[str, Any]:
    return {"decider": decision_model}


def _until(check: Callable[[], bool]) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not check():
        assert time.monotonic() < deadline, "the engine never got there"
        time.sleep(0.02)


def _wake_ups() -> list[str]:
    """The Wake-up runs started, as Admins' trace lists them."""
    with closing(connect()) as database:
        return [run.id for run in runs.recent(database, trigger="event", limit=20)]


def test_a_change_no_routine_owns_starts_its_wake_up_with_no_coordinator_run(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    ambient(rpc, browser)
    fake_openai.reply("Only the issue's label changed; nothing for the user.")

    assert post(browser, body(when=clock.now.timestamp()), delivery="one").status_code == 200

    _until(lambda: len(_wake_ups()) == 1)
    assert not any(is_coordinator_call(each) for each in fake_openai.side_requests)


def test_changes_on_one_thread_start_one_wake_up_at_a_time(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    ambient(rpc, browser)
    working = Hold()
    fake_openai.reply(working, "The first change is checked.")
    fake_openai.reply("The second change is checked.")

    assert post(browser, body(when=clock.now.timestamp()), delivery="one").status_code == 200
    working.wait_reached()
    try:
        assert (
            post(browser, body(when=clock.now.timestamp() + 1), delivery="two").status_code == 200
        )
        time.sleep(0.75)
        assert len(_wake_ups()) == 1
    finally:
        working.release()

    _until(lambda: len(_wake_ups()) == 2)


def test_a_linear_change_the_decision_model_leaves_asleep_starts_no_wake_up(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    ambient(rpc, browser)
    decision_model.yes = {}

    assert post(browser, body(when=clock.now.timestamp()), delivery="one").status_code == 200

    _until(lambda: bool(decision_model.states))
    time.sleep(0.75)
    assert _wake_ups() == []
