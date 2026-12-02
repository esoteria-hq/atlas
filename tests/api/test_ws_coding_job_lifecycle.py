"""Every coding job ends once and is heard: a job whose launching turn failed is still followed and
its end handed to the chat; the card's Stop pressed as the job finishes keeps that end as any read
of it does, its work pushed and its pull request opened; a job whose end a later turn of the chat
was handed stays reachable by that chat's follow-ups, dump and work view; and a job's model token
that lapsed while the job still runs comes back once the engine sees it working again."""

import time
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from tests.api.cloud_computers import name_cloud_computer
from tests.api.picked_repository import commit
from tests.api.picked_repository import fake_providers as fake_providers
from tests.api.picked_repository import github as github
from tests.api.picked_repository import picked as picked
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.api.test_ws_coding_jobs import LAUNCH, RELAY, coding_agent, output, relay_status
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_github import FakeGitHub
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, task_note
from tests.fakes.reviewer import blocked, review
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

PR = "https://github.com/acme/private/pull/9"
MOBILE = "Also fix the mobile layout: the login button falls off the screen below 400px."


@pytest.fixture(autouse=True)
def named(picked: str) -> None:
    name_cloud_computer()
    with paths.config_file().open("a") as written:
        written.write(f"model_relay: {RELAY}\n")


def _listed(rpc: Rpc, session: str) -> Json:
    [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
    return card


def _until_state(rpc: Rpc, session: str, state: str) -> Json:
    deadline = time.monotonic() + HANG_GUARD
    while (card := _listed(rpc, session))["state"] != state:
        assert time.monotonic() < deadline, card
        time.sleep(0.05)
    return card


def _last_said(rpc: Rpc, session: str) -> str:
    return rpc.call("session.history", {"session_id": session})["messages"][-1]["text"]


def _requests(fake_cloud_computer: FakeCloudComputer, path: str) -> list[Json]:
    return [r.body for r in fake_cloud_computer.requests if r.path == path]


def _says(text: str) -> ToolCall:
    return ToolCall("SendToUser", {"content": text, "end_turn": True})


def test_a_job_whose_launching_turn_failed_is_followed_and_its_end_wakes_the_chat(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_openai.reply(coding_agent(LAUNCH))
    fake_openai.fail(400, message="The model refused the request.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Fix the login loop in our site's repo")
    [launching] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert launching["status"] == "failed"
    job_id = _until_state(rpc, session, "working")["id"]

    fake_openai.reply(_says("The login fix is done."))
    commit(fake_cloud_computer.coding_checkout(job_id), {"login.py": "fixed\n"}, "Stop the loop")
    fake_cloud_computer.finish_coding_job(job_id, summary="Fixed.")
    rpc.events_until_complete(session_id=session)

    assert _last_said(rpc, session) == "The login fix is done."
    assert PR in task_note(fake_openai.requests[-1])
    ended = _listed(rpc, session)
    assert (ended["state"], ended["pull_request"]) == ("done", {"url": PR, "state": "open"})


def test_stop_on_the_card_as_the_job_finishes_keeps_its_end_with_its_pull_request(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    github: FakeGitHub,
) -> None:
    fake_openai.reply(coding_agent(LAUNCH))
    fake_openai.reply("I've handed the login fix to a coding job.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Fix the login loop in our site's repo")
    job_id = output(fake_openai, "launch")["job_id"]
    checkout = fake_cloud_computer.coding_checkout(job_id)
    tip = commit(checkout, {"login.py": "fixed\n"}, "Stop the loop")
    fake_cloud_computer.finishing_as_cancelled(job_id, summary="Fixed the loop.")
    fake_openai.reply("The login fix finished just as you stopped it; its pull request is open.")

    stopped = rpc.call("coding_job.stop", {"job_id": job_id})["card"]

    assert (stopped["state"], stopped["pull_request"]) == ("done", {"url": PR, "state": "open"})
    assert github.git.tip(f"atlas/{job_id}") == tip
    rpc.events_until_complete(session_id=session)
    note = task_note(fake_openai.requests[-1])
    assert "Fixed the loop." in note and f"Pull request: {PR}" in note


def _allowed_on_its_card(fake_openai: FakeOpenAI, rpc: Rpc) -> tuple[str, str]:
    """A launch Auto Review held, allowed on its card, so its job runs under a turn that had
    already answered. The chat's session and the job's id."""
    review(fake_openai, blocked("Nobody asked for this coding job.", None))
    retry = {**LAUNCH, "request_approval": True, "block_reason": "Nobody asked for it."}
    fake_openai.reply(coding_agent(LAUNCH, "first"))
    fake_openai.reply(coding_agent(retry, "retry"))
    fake_openai.reply("It needs your approval first.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Fix the login loop in our site's repo")
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    fake_openai.reply("The coding job has started.")
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    rpc.events_until_complete(session_id=session)
    return session, _until_state(rpc, session, "working")["id"]


def test_a_job_handed_to_a_later_turn_takes_that_chats_follow_up_dump_and_work_view(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, job_id = _allowed_on_its_card(fake_openai, rpc)
    [launch] = _requests(fake_cloud_computer, "/coding/start")
    fake_openai.reply(_says("The login fix is done."))
    commit(fake_cloud_computer.coding_checkout(job_id), {"login.py": "fixed\n"}, "Stop the loop")
    fake_cloud_computer.finish_coding_job(job_id, summary="Fixed.")
    rpc.events_until_complete(session_id=session)
    assert _last_said(rpc, session) == "The login fix is done."

    fake_openai.reply(coding_agent({"action": "reply", "job_id": job_id, "prompt": MOBILE}, "more"))
    fake_openai.reply(coding_agent({"action": "dump", "job_id": job_id}, "dump"))
    fake_openai.reply("I've sent the mobile layout to the same coding job.")
    rpc.submit(session, "Also fix the mobile layout")

    replied = output(fake_openai, "more")
    assert (replied["job_id"], replied["state"]) == (job_id, "working"), replied
    [sent] = _requests(fake_cloud_computer, "/coding/reply")
    # The task the cloud computer holds the job for is the one that launched it.
    assert sent["from_task_id"] == launch["task_id"]
    dumped = output(fake_openai, "dump")
    assert dumped["path"] == f"~/coding-jobs/{job_id}.transcript.jsonl", dumped
    work = rpc.call("coding_job.work", {"job_id": job_id})
    assert work["unavailable"] is None
    assert MOBILE in [entry["text"] for entry in work["entries"]]


def test_a_lapsed_token_comes_back_once_the_engine_sees_its_job_working_again(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    fake_openai.reply(coding_agent(LAUNCH))
    fake_openai.reply("I've handed the login fix to a coding job.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Fix the login loop in our site's repo")
    [launch] = _requests(fake_cloud_computer, "/coding/start")
    token = launch["model_relay"]["token"]
    fake_openai.reply("Still on it.")

    # The engine can't read the job for 16 minutes: its token lapses meanwhile.
    fake_cloud_computer.down = True
    clock.now += timedelta(minutes=16)
    assert relay_status(browser, token) == 401

    # Read working again, the job's own token works again: nothing else reaches its agent.
    fake_cloud_computer.down = False
    deadline = time.monotonic() + HANG_GUARD
    while relay_status(browser, token) != 200:
        assert time.monotonic() < deadline, "the lapsed token was never renewed"
        time.sleep(0.2)

    # Its end ends the token for good.
    fake_openai.reply("The login fix is done.")
    fake_cloud_computer.finish_coding_job(launch["job_id"], summary="Fixed.")
    rpc.events_until_complete(session_id=session)
    assert _listed(rpc, session)["state"] == "done"
    assert relay_status(browser, token) == 401
