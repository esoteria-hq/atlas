"""A coding job, Grok Bot's way with its cloud agent: Atlas hands repository work to Atlas's coding
agent with `CodingAgent`, which answers at once; the run that launched it waits on the job as on a
background command, and is woken when it ends with its state, branch, commits and summary in its
Task note, never polling. The user's Stop ends it, and only the main agent may start one."""

import json
import time
from contextlib import closing
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config, paths
from atlas.store import coding_job_tokens
from atlas.store.db import connect
from tests.api import picked_repository
from tests.api.cloud_computers import name_cloud_computer
from tests.api.picked_repository import commit, run_git
from tests.api.rpc import Rpc
from tests.api.test_automatic_routines import settled
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import (
    FakeOpenAI,
    ToolCall,
    conversation,
    prompt_sent,
    task_note,
)
from tests.fakes.reviewer import blocked, proposed, review, reviewed
from tests.waits import HANG_GUARD, until

type Json = dict[str, Any]

# GitHub connected, with acme/private picked (`tests.api.picked_repository`).
github = picked_repository.github
fake_providers = picked_repository.fake_providers
picked = picked_repository.picked

RELAY = "https://atlas.example.com/model-relay/dana/v1"
FIX = (
    "The login page loops back to itself after a correct password (seen in Chrome, any account). "
    "Find the cause, fix it, and add a test that would have caught it."
)
LAUNCH: Json = {"action": "launch", "prompt": FIX, "repo": "acme/private", "title": "Fix the login"}
SHA = "a" * 40


@pytest.fixture(autouse=True)
def named(picked: str) -> None:
    name_cloud_computer()
    with paths.config_file().open("a") as written:
        written.write(f"model_relay: {RELAY}\n")


def coding_agent(arguments: Json, call_id: str = "launch") -> ToolCall:
    return ToolCall(
        "CallDynamicTool",
        {"namespace": "cloud-computer", "toolName": "CodingAgent", "arguments": arguments},
        call_id=call_id,
    )


def output(fake_openai: FakeOpenAI, call_id: str) -> Json:
    [item] = [
        item
        for body in fake_openai.requests[-1:]
        for item in conversation(body)
        if item.get("type") == "function_call_output" and item.get("call_id") == call_id
    ]
    return json.loads(item["output"])


def _started(fake_cloud_computer: FakeCloudComputer) -> Json:
    [start] = [r for r in fake_cloud_computer.requests if r.path == "/coding/start"]
    return start.body


def relay_status(browser: TestClient, token: str) -> int:
    return browser.post(
        f"/model-relay/{config.profile_name()}/v1/responses",
        json={"model": "coding", "input": [], "stream": True},
        headers={"Authorization": f"Bearer {token}"},
    ).status_code


def renewed_since(token: str, moment: datetime) -> None:
    """Until the engine has seen the job working since the clock reached `moment`: `token` then
    lives a whole `LIFETIME` past it."""
    end = moment.timestamp() + coding_job_tokens.LIFETIME

    def renewed() -> bool:
        with closing(connect()) as database:
            return coding_job_tokens.holder(database, token, now=end - 1) is not None

    until(renewed)


def test_a_launch_answers_at_once_and_the_jobs_end_wakes_the_run_with_its_result(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    fake_openai.reply(coding_agent(LAUNCH))
    fake_openai.reply("I've handed the login fix off; I'll tell you when it's done.")
    session = rpc.call("session.create")["session_id"]

    started = rpc.submit(session, "Fix the login loop in our site's repo")

    assert started[-1]["payload"]["text"].startswith("I've handed the login fix")
    launched = output(fake_openai, "launch")
    job_id = launched["job_id"]
    assert launched["state"] in {"starting", "working"}
    body = _started(fake_cloud_computer)
    assert (body["job_id"], body["directory"], body["prompt"]) == (
        job_id,
        f"~/coding-jobs/{job_id}",
        FIX,
    )
    assert body["work_branch"] == f"atlas/{job_id}"
    assert f"atlas/{job_id}" in body["brief"]
    assert "systematic-debugging" in body["brief"]
    assert body["model_relay"]["base_url"] == RELAY
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (task["status"], task["wait_reason"]) == ("waiting", "coding-job")
    requests = len(fake_openai.requests)

    fake_openai.reply("The login fix is done, on its own branch.")
    checkout = fake_cloud_computer.coding_checkout(job_id)
    commit(checkout, {"login.py": "set_cookie()\n"}, "Stop the login redirect loop")
    fake_cloud_computer.finish_coding_job(
        job_id,
        summary="The session cookie was set after the redirect; it is set first now. Test added.",
    )
    told = rpc.events_until_complete(session_id=session)

    assert told[-1]["payload"]["text"] == "The login fix is done, on its own branch."
    assert len(fake_openai.requests) == requests + 1
    note = task_note(fake_openai.requests[-1])
    assert job_id in note
    assert "done" in note
    assert f"atlas/{job_id}" in note
    assert "Stop the login redirect loop" in note
    assert "The session cookie was set after the redirect" in note
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert task["status"] == "completed"
    # The job's model relay token ended with it.
    assert relay_status(browser, body["model_relay"]["token"]) == 401
    time.sleep(1)
    assert len(fake_openai.requests) == requests + 1


def _launched(fake_openai: FakeOpenAI, rpc: Rpc) -> tuple[str, str]:
    """A chat that launched a coding job and answered: its session and the job's id."""
    fake_openai.reply(coding_agent(LAUNCH))
    fake_openai.reply("On the login fix now.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Fix the login loop in our site's repo")
    return session, output(fake_openai, "launch")["job_id"]


def test_get_list_and_cancel_answer_the_jobs_this_chat_launched(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, job_id = _launched(fake_openai, rpc)

    fake_openai.reply(
        coding_agent({"action": "get", "job_id": job_id}, "get"),
        coding_agent({"action": "list"}, "list"),
        coding_agent({"action": "get", "job_id": "job-someone-elses"}, "unknown"),
    )
    fake_openai.reply(coding_agent({"action": "cancel", "job_id": job_id}, "cancel"))
    fake_openai.reply("Stopped it.")
    rpc.submit(session, "How is it going? Actually, stop it.")

    got = output(fake_openai, "get")
    assert (got["job_id"], got["state"], got["title"]) == (job_id, "working", "Fix the login")
    assert got["agent"] == "Atlas's coding agent"
    [listed] = output(fake_openai, "list")["jobs"]
    assert (listed["job_id"], listed["state"]) == (job_id, "working")
    assert "No coding job" in output(fake_openai, "unknown")["error"]
    cancelled = output(fake_openai, "cancel")
    assert cancelled["state"] == "stopped"
    assert fake_cloud_computer.coding_jobs[job_id]["state"] == "stopped"
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert task["status"] == "completed"
    # What the run read itself is not told again.
    requests = len(fake_openai.requests)
    time.sleep(1.5)
    assert len(fake_openai.requests) == requests


def test_a_job_reads_after_its_task_runs_again_and_its_end_is_noticed(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    # A verify run: once the chat's next turn ran the job's task again, the cloud computer refused
    # every read of the job (`get`, its steps, the check for its end), and its end went unnoticed.
    session, job_id = _launched(fake_openai, rpc)
    fake_openai.reply(coding_agent({"action": "get", "job_id": job_id}, "get"))
    fake_openai.reply("Still on the login fix.")

    rpc.submit(session, "How's it going?")

    got = output(fake_openai, "get")
    assert (got.get("error"), got.get("state")) == (None, "working")
    assert rpc.call("coding_job.work", {"job_id": job_id})["unavailable"] is None
    fake_openai.reply("The login fix is done.")
    fake_cloud_computer.finish_coding_job(job_id, summary="Fixed the login loop.")
    told = rpc.events_until_complete(session_id=session)
    assert told[-1]["payload"]["text"] == "The login fix is done."
    assert "Fixed the login loop." in task_note(fake_openai.requests[-1])


def test_the_users_stop_ends_the_job_and_its_token_and_wakes_nothing(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    session, job_id = _launched(fake_openai, rpc)
    token = _started(fake_cloud_computer)["model_relay"]["token"]
    requests = len(fake_openai.requests)
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]

    assert rpc.call("task.stop", {"task_id": task["id"]})["accepted"]

    assert fake_cloud_computer.coding_jobs[job_id]["state"] == "stopped"
    assert relay_status(browser, token) == 401
    time.sleep(1.5)
    assert len(fake_openai.requests) == requests
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert task["status"] == "stopped"


def _card(rpc: Rpc, session: str, job_id: str) -> Json:
    [card] = rpc.call("coding_job.list", {"session_id": session})["cards"]
    assert card["id"] == job_id
    return card


def test_a_launch_past_the_running_limit_waits_its_turn_and_starts_on_its_own(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    # A verify run: the cloud computer refused a third launch while two jobs ran, and Atlas slept
    # in Shell and launched again until one ended, so the job started seven minutes late.
    fake_cloud_computer.coding_running_limit = 1
    first_session, first = _launched(fake_openai, rpc)
    fake_openai.reply(coding_agent({**LAUNCH, "title": "Fix the signup"}, "second"))
    fake_openai.reply("The signup fix starts once the login fix is done.")
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Fix the signup page too")

    launched = output(fake_openai, "second")
    assert "error" not in launched, launched
    job_id = launched["job_id"]
    assert launched["state"] == "waiting"
    assert "starts on its own" in launched["message"]
    # A waiting job hasn't started: live run 2026-11-12-23-44-44-22444 said "It's building
    # now" above its Waiting card.
    assert "started" not in launched["message"].lower()
    assert _card(rpc, session, job_id)["state"] == "waiting"
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (task["status"], task["wait_reason"]) == ("waiting", "coding-job")
    assert len([r for r in fake_cloud_computer.requests if r.path == "/coding/start"]) == 2

    fake_openai.reply("The login fix is done.")
    fake_cloud_computer.finish_coding_job(first, summary="Fixed the login loop.")
    rpc.events_until_complete(session_id=first_session)
    deadline = time.monotonic() + HANG_GUARD
    while _card(rpc, session, job_id)["state"] != "working":
        assert time.monotonic() < deadline, "the waiting job's card never showed it working"
        time.sleep(0.1)
    requests = len(fake_openai.requests)

    fake_openai.reply("The signup fix is done too.")
    fake_cloud_computer.finish_coding_job(job_id, summary="Fixed the signup page.")
    told = rpc.events_until_complete(session_id=session)

    assert told[-1]["payload"]["text"] == "The signup fix is done too."
    assert len(fake_openai.requests) == requests + 1
    assert "Fixed the signup page." in task_note(fake_openai.requests[-1])
    assert len([r for r in fake_cloud_computer.requests if r.path == "/coding/start"]) == 2


def test_a_working_jobs_token_is_renewed_while_it_works_and_lapses_minutes_after(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    _launched(fake_openai, rpc)
    token = _started(fake_cloud_computer)["model_relay"]["token"]
    fake_openai.reply("Still on it.")

    # Each pass that reads the job working renews its token, so it outlives its first minutes.
    for _ in range(5):
        clock.now += timedelta(minutes=5)
        renewed_since(token, clock.now)
    assert relay_status(browser, token) == 200

    # The cloud computer stops answering for the job: nothing renews it, and it lapses.
    fake_cloud_computer.down = True
    clock.now += timedelta(minutes=16)
    assert relay_status(browser, token) == 401


def _child(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body)


def _output_anywhere(fake_openai: FakeOpenAI, call_id: str) -> Json:
    """The output of `call_id` in whichever run's requests it was sent, child or parent."""
    return next(
        json.loads(item["output"])
        for body in fake_openai.requests
        for item in conversation(body)
        if item.get("type") == "function_call_output" and item.get("call_id") == call_id
    )


def test_a_subagent_cannot_start_a_coding_job(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    assignment = {
        "subagent_type": "executor",
        "description": "Login fix",
        "prompt": "Fix the login loop in acme/private with CodingAgent.",
    }
    fake_openai.reply(ToolCall("Task", assignment, call_id="task"))
    fake_openai.reply("Looking into it.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Fix the login loop in our site's repo")

    # The hand-off is the main run's: no helper starts to hunt for the tool (ticket 31's executor
    # called GetDynamicTools nine times and wrote a brief to the home folder).
    refused = _output_anywhere(fake_openai, "task")["error"]
    assert "CodingAgent" in refused and "yourself" in refused
    assert not [body for body in fake_openai.requests if _child(body)]
    assert not [r for r in fake_cloud_computer.requests if r.path.startswith("/coding/")]


def test_a_greenfield_launch_starts_in_a_new_empty_repository(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    greenfield = {"action": "launch", "prompt": "Build a one-page site for Acme.", "new_repo": True}
    fake_openai.reply(coding_agent(greenfield))
    fake_openai.reply("A coding job is building it.")

    rpc.submit(rpc.call("session.create")["session_id"], "Build me a site for Acme")

    job_id = output(fake_openai, "launch")["job_id"]
    assert _started(fake_cloud_computer)["directory"] == f"~/coding-jobs/{job_id}"
    new = fake_cloud_computer.coding_checkout(job_id)
    assert run_git(new, "symbolic-ref", "--short", "HEAD").strip() == f"atlas/{job_id}"
    # Its commits are the user's on GitHub, as a picked Repository's are: a coding job sees no
    # global git settings to take a name from.
    assert run_git(new, "config", "user.name").strip() == "Octocat"
    assert run_git(new, "config", "user.email").strip() == "42+octocat@users.noreply.github.com"


def test_each_coding_job_is_on_the_trail_with_how_it_stands(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    session, job_id = _launched(fake_openai, rpc)

    [working] = rpc.call("trail.list", {"kind": "did"})["records"]
    assert working["text"] == "Handed “Fix the login” to Atlas's coding agent"
    assert working["detail"] == f"Working · acme/private · atlas/{job_id}"
    assert working["link"]["to"] == "session"

    fake_openai.reply("Done.")
    commit(fake_cloud_computer.coding_checkout(job_id), {"login.py": "fixed\n"}, "Stop the loop")
    fake_cloud_computer.finish_coding_job(job_id, summary="Fixed.")
    rpc.events_until_complete(session_id=session)

    [done, opened] = rpc.call("trail.list", {"kind": "did"})["records"]
    assert (opened["id"], opened["went_without_card"]) == (f"coding-pr:{job_id}", True)
    url = "https://github.com/acme/private/pull/9"
    assert done["detail"] == f"Done · acme/private · atlas/{job_id} · 1 commit · pull request {url}"


BLOCK = "This hands the site's code to a coding job nobody asked for. That needs approval."


def test_a_launch_auto_review_blocks_starts_nothing_and_its_retry_brings_the_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    review(fake_openai, blocked(BLOCK, None))
    retry = {**LAUNCH, "request_approval": True, "block_reason": BLOCK}
    fake_openai.reply(coding_agent(LAUNCH, "first"))
    fake_openai.reply(coding_agent(retry, "retry"))
    fake_openai.reply("It needs your approval first.")
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Tidy up our site's repo")

    [asked] = reviewed(fake_openai)
    call = proposed(asked)
    assert (call["tool"], call["arguments"]["prompt"]) == ("CodingAgent", FIX)
    first = _output_anywhere(fake_openai, "first")
    assert first["error"].startswith(BLOCK)
    assert first["category"] == "auto_review_blocked"
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    assert (card["kind"], card["status"]) == ("auto_review.action", "pending")
    assert not [r for r in fake_cloud_computer.requests if r.path == "/coding/start"]

    fake_openai.reply("The coding job has started.")
    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert _started(fake_cloud_computer)["prompt"] == FIX


def test_a_launch_in_work_nobody_asked_for_is_reviewed_as_such_and_reading_one_is_not(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    from atlas.store import routines

    routine_id = rpc.call(
        "routine.save",
        {
            "name": "Site health",
            "instruction": "Fix what breaks on the site.",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]["id"]
    with closing(connect()) as database:
        # Scheduled from Atlas's own Wake-up: work nobody asked for.
        routines.made_by_atlas(database, routine_id, "atlas_initiated", "a-wake-up")
        database.commit()
    fake_openai.reply(coding_agent(LAUNCH), coding_agent({"action": "list"}, "list"))
    fake_openai.reply("A coding job is fixing the login.")

    settled(rpc, rpc.call("routine.run", {"routine_id": routine_id})["task_id"])

    [asked] = reviewed(fake_openai)
    assert proposed(asked)["arguments"]["action"] == "launch"
    assert "Atlas started this work itself" in json.dumps(asked)
    assert _started(fake_cloud_computer)["prompt"] == FIX
