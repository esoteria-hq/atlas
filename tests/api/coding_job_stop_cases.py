"""What the tests of a coding job's Stop share (tests/api/test_ws_coding_job_stops_*.py): the
own coding agents switched on, the Vault's key, a job launched in a chat, every way its task
stops, and what the cloud computer and the Mac are asked as it does."""

import base64
import time
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api import task_recovery
from atlas.store import tasks
from atlas.store.db import connect
from tests.api.fake_mac import FakeMac
from tests.api.loop_passes import Passes
from tests.api.own_coding_agents import switch_on
from tests.api.picked_repository import fake_providers as fake_providers
from tests.api.picked_repository import github as github
from tests.api.picked_repository import picked as picked
from tests.api.rpc import Rpc
from tests.api.test_ws_coding_job_on_the_mac import working
from tests.api.test_ws_coding_jobs import LAUNCH, coding_agent, output, relay_status
from tests.api.test_ws_coding_jobs import named as named
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

KEY = "sk-ant-api03-dana-own-claude-key-0123456789abcdef"


@pytest.fixture(autouse=True)
def own_coding_agents_on() -> None:
    switch_on()


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())


def job_launched(fake_openai: FakeOpenAI, rpc: Rpc, agent: str) -> tuple[str, str, str]:
    """A chat whose run launched a job with `agent` on the cloud computer and answered: its
    session, its task and the job's id."""
    if agent == "claude_code":
        rpc.call("secret.save", {"name": "ANTHROPIC_API_KEY", "value": KEY})
    launch = {**LAUNCH, "agent": agent, "where": "cloud_computer"}
    fake_openai.reply(coding_agent(launch))
    fake_openai.reply("A coding job is on the login fix.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Fix the login loop in our site's repo")
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    return session, task["id"], output(fake_openai, "launch")["job_id"]


def stop_by(
    path: str,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    launched: tuple[str, str, str],
) -> None:
    session, task, job = launched
    match path:
        case "the chat's Stop":
            rpc.call("session.interrupt", {"session_id": session})
        case "the card's Stop":
            rpc.call("coding_job.stop", {"job_id": job})
        case "stop in words":
            fake_openai.reply(coding_agent({"action": "cancel", "job_id": job}, "cancel"))
            fake_openai.reply("Stopped the coding job.")
            rpc.submit(session, "Stop the coding job.")
        case "the task's Stop":
            rpc.call("task.stop", {"task_id": task})
        case _:
            assert path == "recovery", path
            # As the engine stops a task itself: the store alone, nobody's press.
            with closing(connect()) as database:
                tasks.stop(database, task, now=clock.now.timestamp())
                database.commit()


def cancels_asked(fake_cloud_computer: FakeCloudComputer, job_id: str) -> list[Json]:
    return [
        r.body
        for r in fake_cloud_computer.requests
        if r.path == "/coding/cancel" and r.body["job_id"] == job_id
    ]


def until_cancelled(fake_cloud_computer: FakeCloudComputer, job_id: str) -> list[Json]:
    deadline = time.monotonic() + HANG_GUARD
    while not (cancels := cancels_asked(fake_cloud_computer, job_id)):
        assert time.monotonic() < deadline, "the job was never cancelled on the cloud computer"
        time.sleep(0.05)
    return cancels


PATHS = ["the chat's Stop", "the card's Stop", "stop in words", "the task's Stop", "recovery"]


def stop_on_the_mac(
    path: str,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    mac: FakeMac,
    launched: tuple[str, str, str],
) -> None:
    """Stop the Mac's job's task by `path`, answering the Mac's `coding.stop` as it ends it."""
    session, _, job_id = launched
    asked = None
    match path:
        case "the chat's Stop":
            asked = rpc.send("session.interrupt", {"session_id": session})
        case "the card's Stop":
            asked = rpc.send("coding_job.stop", {"job_id": job_id})
        case "stop in words":
            fake_openai.reply(coding_agent({"action": "cancel", "job_id": job_id}, "cancel"))
            fake_openai.reply("Stopped the coding job.")
            rpc.call("prompt.submit", {"session_id": session, "text": "Stop the coding job."})
        case _:
            stop_by(path, rpc, fake_openai, clock, launched)
    stop = mac.next_ask()
    assert (stop["method"], stop["params"]) == ("coding.stop", {"job_id": job_id})
    mac.answer(stop, {**working(job_id), "state": "stopped"})
    if asked is not None:
        rpc.answer(asked)
    if path == "stop in words":
        rpc.events_until_complete(session_id=session)


@pytest.fixture
def upkeep_passes(monkeypatch: pytest.MonkeyPatch) -> Passes:
    """The cloud computer's upkeep passes, which send each Stop still owed, every tenth of a
    second."""
    monkeypatch.setattr(task_recovery, "UPKEEP_EVERY", 0.1)
    return Passes(monkeypatch, "atlas.api.task_recovery._upkeep")


def stops_on_the_cloud_computer(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
    upkeep_passes: Passes,
    agent: str,
    path: str,
) -> None:
    """A job `agent` runs on the cloud computer, its task stopped by `path`: the cloud computer
    is told to cancel it, as the job's own task; its card shows it stopped; Atlas's coding agent's
    model relay token ends with it; and once the cancel landed, no later pass asks again."""
    session, task, job_id = launched = job_launched(fake_openai, rpc, agent)
    [start] = [r.body for r in fake_cloud_computer.requests if r.path == "/coding/start"]

    stop_by(path, rpc, fake_openai, clock, launched)

    [cancel, *_] = until_cancelled(fake_cloud_computer, job_id)
    # Asked as the job's own task, which the cloud computer holds the job under.
    assert (cancel["session_id"], cancel["task_id"]) == (session, task)
    assert fake_cloud_computer.coding_jobs[job_id]["state"] == "stopped"
    [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
    assert card["state"] == "stopped"
    if agent == "atlas":
        assert relay_status(browser, start["model_relay"]["token"]) == 401
    # Once it landed, later passes don't ask again (a press and a pass may both have sent it): a
    # whole pass lets a send on its way land, and two more send nothing.
    upkeep_passes.wait()
    sent = len(cancels_asked(fake_cloud_computer, job_id))
    upkeep_passes.wait(more=3)
    assert len(cancels_asked(fake_cloud_computer, job_id)) == sent <= 2
